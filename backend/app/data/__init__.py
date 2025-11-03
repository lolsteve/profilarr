from flask import Blueprint, request, jsonify
import logging
import os
import yaml
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from .utils import (get_category_directory, load_yaml_file, validate,
                    save_yaml_file, update_yaml_file, get_file_modified_date,
                    test_regex_pattern, test_format_conditions,
                    check_delete_constraints, filename_to_display)
from ..db import (add_format_to_renames, remove_format_from_renames,
                  is_format_in_renames, get_all_formats_in_renames)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
bp = Blueprint('data', __name__)


@bp.route('/<string:category>', methods=['GET'])
def retrieve_all(category):
    try:
        total_start = time.perf_counter()

        directory = get_category_directory(category)

        list_start = time.perf_counter()
        files = [f for f in os.listdir(directory) if f.endswith('.yml')]
        list_ms = (time.perf_counter() - list_start) * 1000.0
        logger.debug(f"Found {len(files)} files in {category}")

        if not files:
            logger.info(
                f"retrieve_all[{category}] files=0 errors=0 list_ms={list_ms:.2f} total_ms={(time.perf_counter()-total_start)*1000.0:.2f}")
            return jsonify([]), 200

        result = []
        errors = 0
        load_ms_total = 0.0
        rename_ms_total = 0.0
        assemble_ms_total = 0.0

        # Prefetch rename set once for custom_format
        renames_set = None
        if category == 'custom_format':
            rename_prefetch_start = time.perf_counter()
            try:
                renames_set = get_all_formats_in_renames()
            except Exception:
                # Fall back to per-name lookup if needed
                renames_set = None
            rename_ms_total += (time.perf_counter() - rename_prefetch_start) * 1000.0
        def process_file(file_name: str):
            file_path = os.path.join(directory, file_name)
            local_load_ms = 0.0
            local_rename_ms = 0.0
            local_assemble_ms = 0.0
            try:
                load_start = time.perf_counter()
                content = load_yaml_file(file_path)
                local_load_ms += (time.perf_counter() - load_start) * 1000.0

                if category == 'custom_format':
                    rename_start = time.perf_counter()
                    if renames_set is not None:
                        include_in_rename = content['name'] in renames_set
                    else:
                        include_in_rename = is_format_in_renames(content['name'])
                    local_rename_ms += (time.perf_counter() - rename_start) * 1000.0
                    content['metadata'] = {
                        'includeInRename': include_in_rename
                    }

                assemble_start = time.perf_counter()
                item = {
                    "file_name": file_name,
                    "content": content,
                    "modified_date": get_file_modified_date(file_path)
                }
                local_assemble_ms += (time.perf_counter() - assemble_start) * 1000.0
                return (item, None, local_load_ms, local_rename_ms, local_assemble_ms)
            except yaml.YAMLError as e:
                return ({
                    "file_name": file_name,
                    "error": "Failed to parse YAML"
                }, e, local_load_ms, local_rename_ms, local_assemble_ms)

        max_workers = min(32, (os.cpu_count() or 8) * 5, len(files)) or 1
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(process_file, fn): fn for fn in files}
            for future in as_completed(futures):
                item, err, l_ms, r_ms, a_ms = future.result()
                if err is not None:
                    errors += 1
                else:
                    result.append(item)
                load_ms_total += l_ms
                rename_ms_total += r_ms
                assemble_ms_total += a_ms

        total_ms = (time.perf_counter() - total_start) * 1000.0
        logger.info(
            f"retrieve_all[{category}] timings(ms): list={list_ms:.2f} load_total={load_ms_total:.2f} rename_total={rename_ms_total:.2f} assemble_total={assemble_ms_total:.2f} total={total_ms:.2f}")
        logger.info(
            f"Processed {len(files)} {category} files ({errors} errors) in {total_ms:.2f} ms")
        return jsonify(result), 200

    except ValueError as ve:
        logger.error(ve)
        return jsonify({"error": str(ve)}), 400
    except FileNotFoundError as fnfe:
        logger.error(fnfe)
        return jsonify({"error": str(fnfe)}), 404
    except Exception as e:
        logger.exception("Unexpected error occurred")
        return jsonify({"error": "An unexpected error occurred"}), 500


@bp.route('/<string:category>/<string:name>',
          methods=['GET', 'POST', 'PUT', 'DELETE'])
def handle_item(category, name):
    try:
        directory = get_category_directory(category)
        file_name = f"{name}.yml" if not name.endswith('.yml') else name
        file_path = os.path.join(directory, file_name)

        if request.method == 'GET':
            try:
                content = load_yaml_file(file_path)
                # Add metadata for custom formats
                if category == 'custom_format':
                    content['metadata'] = {
                        'includeInRename':
                        is_format_in_renames(content['name'])
                    }
                return jsonify({
                    "file_name":
                    file_name,
                    "content":
                    content,
                    "modified_date":
                    get_file_modified_date(file_path)
                }), 200
            except FileNotFoundError:
                return jsonify({"error": f"File {file_name} not found"}), 404
            except yaml.YAMLError:
                return jsonify(
                    {"error": f"Failed to parse YAML file {file_name}"}), 500

        elif request.method == 'DELETE':
            if not os.path.exists(file_path):
                return jsonify({"error": f"File {file_name} not found"}), 404

            # Check for references before deleting
            can_delete, error_message = check_delete_constraints(
                category, filename_to_display(name))
            if not can_delete:
                logger.error(
                    f"Delete constraint check failed for {name}: {error_message}"
                )
                return jsonify({"error": error_message}), 409

            try:
                # If it's a custom format, remove from renames table first
                if category == 'custom_format':
                    # Get the format name from the file before deleting it
                    content = load_yaml_file(file_path)
                    format_name = content.get('name')
                    if format_name:
                        # Check if it exists in renames before trying to remove
                        if is_format_in_renames(format_name):
                            remove_format_from_renames(format_name)
                            logger.info(
                                f"Removed {format_name} from renames table")
                        else:
                            logger.info(
                                f"{format_name} was not in renames table")

                # Then delete the file
                os.remove(file_path)
                return jsonify(
                    {"message": f"Successfully deleted {file_name}"}), 200
            except OSError as e:
                logger.error(f"Error deleting file {file_path}: {e}")
                return jsonify({"error": f"Failed to delete {file_name}"}), 500

        elif request.method == 'POST':
            # If a file already exists with that name, conflict
            if os.path.exists(file_path):
                return jsonify({"error":
                                f"File {file_name} already exists"}), 409

            try:
                data = request.get_json()

                if data and 'name' in data:
                    data['name'] = data['name'].strip()

                # Handle rename inclusion for custom formats
                if category == 'custom_format':
                    include_in_rename = data.get('metadata', {}).get(
                        'includeInRename', False)
                    # Remove metadata before saving YAML
                    if 'metadata' in data:
                        del data['metadata']

                if validate(data, category):
                    # Save YAML
                    save_yaml_file(file_path, data, category)

                    # If custom format, handle rename table
                    if category == 'custom_format' and include_in_rename:
                        add_format_to_renames(data['name'])

                    return jsonify(
                        {"message": f"Successfully created {file_name}"}), 201

                return jsonify({"error": "Validation failed"}), 400

            except Exception as e:
                logger.error(f"Error creating file: {e}")
                return jsonify({"error": str(e)}), 500

        elif request.method == 'PUT':
            if not os.path.exists(file_path):
                return jsonify({"error": f"File {file_name} not found"}), 404

            try:
                data = request.get_json()
                logger.info(f"Received PUT data for {name}: {data}")

                if data and 'name' in data:
                    data['name'] = data['name'].strip()
                if data and 'rename' in data:
                    data['rename'] = data['rename'].strip()

                # Handle rename inclusion for custom formats
                if category == 'custom_format':
                    include_in_rename = data.get('metadata', {}).get(
                        'includeInRename', False)

                    # Get current content to check for rename
                    current_content = load_yaml_file(file_path)
                    old_name = current_content.get('name')
                    new_name = data['name']

                    # Handle renames and toggles
                    if old_name != new_name and include_in_rename:
                        # Handle rename while keeping in table
                        remove_format_from_renames(old_name)
                        add_format_to_renames(new_name)
                    elif include_in_rename:
                        # Just turning it on
                        add_format_to_renames(new_name)
                    else:
                        # Turning it off
                        remove_format_from_renames(data['name'])

                    # Remove metadata before saving YAML
                    if 'metadata' in data:
                        del data['metadata']

                # Save YAML
                update_yaml_file(file_path, data, category)
                return jsonify(
                    {"message": f"Successfully updated {file_name}"}), 200

            except Exception as e:
                logger.error(f"Error updating file: {e}")
                return jsonify({"error": str(e)}), 500

    except ValueError as ve:
        logger.error(ve)
        return jsonify({"error": str(ve)}), 400
    except Exception as e:
        logger.exception("Unexpected error occurred")
        return jsonify({"error": "An unexpected error occurred"}), 500


@bp.route('/<string:category>/test', methods=['POST'])
def run_tests(category):
    logger.info(f"Received test request for category: {category}")

    try:
        data = request.get_json()
        if not data:
            logger.warning("Rejected test request - no JSON data provided")
            return jsonify({"error": "No JSON data provided"}), 400

        tests = data.get('tests', [])
        if not tests:
            logger.warning("Rejected test request - no test cases provided")
            return jsonify({"error":
                            "At least one test case is required"}), 400

        if category == 'regex_pattern':
            pattern = data.get('pattern')
            logger.info(f"Processing regex test request - Pattern: {pattern}")

            if not pattern:
                logger.warning("Rejected test request - missing pattern")
                return jsonify({"error": "Pattern is required"}), 400

            success, message, updated_tests = test_regex_pattern(
                pattern, tests)

        elif category == 'custom_format':
            conditions = data.get('conditions', [])
            logger.info(
                f"Processing format test request - Conditions: {len(conditions)}"
            )

            if not conditions:
                logger.warning(
                    "Rejected test request - no conditions provided")
                return jsonify({"error":
                                "At least one condition is required"}), 400

            success, message, updated_tests = test_format_conditions(
                conditions, tests)

        else:
            logger.warning(
                f"Rejected test request - invalid category: {category}")
            return jsonify(
                {"error": "Testing not supported for this category"}), 400

        logger.info(f"Test execution completed - Success: {success}")

        if not success:
            logger.warning(f"Test execution failed - {message}")
            return jsonify({"success": False, "message": message}), 400

        return jsonify({"success": True, "tests": updated_tests}), 200

    except Exception as e:
        logger.warning(f"Unexpected error in test endpoint: {str(e)}",
                       exc_info=True)
        return jsonify({"success": False, "message": str(e)}), 500
