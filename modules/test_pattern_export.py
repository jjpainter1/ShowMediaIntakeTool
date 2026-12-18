import os
import struct
import zlib
from pathlib import Path
from typing import Tuple

# Import from modules.test_patterns (assumed to be available)
try:
    from modules import test_patterns
except ImportError:
    pass  # Will be imported at runtime if needed

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_PNG_UPLOAD_BYTES = 512 * 1024 * 1024  # 512 MB
MAX_PATH_LENGTH = 240
VALID_ON_EXISTS = ("ask", "replace", "skip", "version")

class PatternExportError(ValueError):
    pass

def resolve_output_folder(show_root: Path) -> Path:
    show_root_resolved = show_root.resolve()
    
    if not (show_root_resolved / "show_config.json").is_file():
        raise PatternExportError("That folder does not contain show_config.json. Nothing was saved.")
    
    # Define OUTPUT_FOLDER_PARTS - assuming it's defined in test_patterns module
    try:
        OUTPUT_FOLDER_PARTS = test_patterns.OUTPUT_FOLDER_PARTS
    except AttributeError:
        OUTPUT_FOLDER_PARTS = ("test_patterns",)
    
    target = show_root_resolved.joinpath(*OUTPUT_FOLDER_PARTS)
    
    # Verify every prefix component (including symlinks/junctions) stays inside show_root_resolved
    current = show_root_resolved
    for part in OUTPUT_FOLDER_PARTS:
        current = current / part
        if current.exists() or current.is_symlink():
            if not current.resolve().is_relative_to(show_root_resolved):
                raise PatternExportError("That folder points outside the show. Nothing was saved.")
    
    # Final check for target itself
    if not target.resolve().is_relative_to(show_root_resolved):
        raise PatternExportError("That folder points outside the show. Nothing was saved.")
    
    return target

def verify_target_file_inside_folder(folder: Path, filename: str) -> Path:
    # Reject invalid filenames
    if not filename or any(c in filename for c in ('/', '\\', '\0')) or '..' in filename or not filename.endswith('.png'):
        raise PatternExportError("Invalid test pattern file name. Nothing was saved.")
    
    candidate = folder / filename
    
    folder_resolved = folder.resolve()
    candidate_resolved = candidate.resolve()
    
    # Verify candidate is inside folder
    if candidate_resolved.parent != folder_resolved or not candidate_resolved.is_relative_to(folder_resolved):
        raise PatternExportError("That folder points outside the show. Nothing was saved.")
    
    # Check path length
    if len(str(candidate)) > MAX_PATH_LENGTH:
        raise PatternExportError("That file name would make the path too long for Windows. Use a shorter show folder or screen id.")
    
    return candidate

def next_versioned_filename(folder: Path, base_filename: str) -> str:
    # Extract base and extension
    if not base_filename.endswith('.png'):
        raise PatternExportError("Invalid test pattern file name. Nothing was saved.")
    
    base = base_filename[:-4]  # Remove .png
    
    # Try versions from _v02 to _v99
    for i in range(2, 100):
        versioned_name = f"{base}_v{i:02d}.png"
        if not (folder / versioned_name).exists():
            return versioned_name
    
    raise PatternExportError("Too many versions of that test pattern already exist (up to v99). Nothing was saved.")

def validate_png_bytes(data: bytes, expected_width: int, expected_height: int, label: str) -> None:
    # Basic checks
    if len(data) < 33 or not data.startswith(PNG_SIGNATURE):
        raise PatternExportError("The uploaded file is not a valid PNG image. Nothing was saved.")
    
    offset = 8
    
    # Read first chunk (IHDR)
    if len(data) < 25:  # 4 (length) + 4 (type) + 13 (data) + 4 (crc)
        raise PatternExportError("The uploaded PNG is incomplete or corrupted. Nothing was saved.")
    
    chunk_length = struct.unpack(">I", data[offset:offset+4])[0]
    if chunk_length != 13:
        raise PatternExportError("The uploaded PNG has an invalid IHDR chunk length. Nothing was saved.")
    
    offset += 4
    chunk_type = data[offset:offset+4]
    if chunk_type != b"IHDR":
        raise PatternExportError("The first chunk of the PNG is not IHDR. Nothing was saved.")
    
    offset += 4
    chunk_data = data[offset:offset+13]
    offset += 13
    
    # Verify CRC
    stored_crc = struct.unpack(">I", data[offset:offset+4])[0]
    computed_crc = zlib.crc32(chunk_type + chunk_data) & 0xFFFFFFFF
    if stored_crc != computed_crc:
        raise PatternExportError("The IHDR chunk CRC is invalid. Nothing was saved.")
    
    offset += 4
    
    # Parse IHDR data
    try:
        width, height, bit_depth, color_type, compression, filter_method, interlace = struct.unpack(">IIBBBBB", chunk_data)
    except struct.error:
        raise PatternExportError("The IHDR chunk is malformed. Nothing was saved.")
    
    if width != expected_width or height != expected_height:
        raise PatternExportError(f"The image sent is {width} x {height} but {label} should be {expected_width} x {expected_height}. Nothing was saved.")
    
    if bit_depth != 8 or interlace != 0 or color_type not in (2, 6):
        raise PatternExportError("Test pattern PNG must be 8-bit non-interlaced RGB or RGBA. Nothing was saved.")
    
    # Walk remaining chunks
    while offset < len(data):
        if offset + 8 > len(data):
            raise PatternExportError("The uploaded PNG is incomplete or corrupted (missing IEND). Nothing was saved.")
        
        chunk_length = struct.unpack(">I", data[offset:offset+4])[0]
        chunk_type = data[offset+4:offset+8]
        
        if offset + 12 + chunk_length > len(data):
            raise PatternExportError("The uploaded PNG is incomplete or corrupted (missing IEND). Nothing was saved.")
        
        # Check for IEND
        if chunk_type == b"IEND":
            # Verify IEND has zero length and correct CRC
            if chunk_length != 0:
                raise PatternExportError("The uploaded PNG has an invalid IEND chunk. Nothing was saved.")
            
            stored_crc = struct.unpack(">I", data[offset+8:offset+12])[0]
            computed_crc = zlib.crc32(b"IEND") & 0xFFFFFFFF
            if stored_crc != computed_crc:
                raise PatternExportError("The IEND chunk CRC is invalid. Nothing was saved.")
            
            # Check for trailing garbage after IEND
            if offset + 12 < len(data):
                raise PatternExportError("The uploaded PNG has trailing data after IEND. Nothing was saved.")
            
            return
        
        # Move to next chunk
        offset += 8 + chunk_length + 4  # length + type + data + crc
    
    # If we get here, no IEND was found
    raise PatternExportError("The uploaded PNG is incomplete or corrupted (missing IEND). Nothing was saved.")

def cleanup_stray_part_files(folder: Path) -> None:
    if folder.is_dir():
        for f in folder.iterdir():
            if f.name.endswith('.smit-part'):
                try:
                    f.unlink()
                except OSError:
                    pass

def write_pattern_png(folder: Path, filename: str, data: bytes, expected_width: int, expected_height: int, label: str, *, allow_overwrite: bool) -> dict:
    # Validate PNG
    validate_png_bytes(data, expected_width, expected_height, label)
    
    # Create folder if needed
    folder.mkdir(parents=True, exist_ok=True)
    
    # Verify target file location
    target = verify_target_file_inside_folder(folder, filename)
    
    # Clean stray part files
    cleanup_stray_part_files(folder)
    
    existed = target.exists()
    
    if existed and not allow_overwrite:
        raise PatternExportError(f"{filename} already exists and overwrite was not confirmed. Nothing was saved.")
    
    # Write atomically using temp file
    tmp_path = folder / f".{filename}.smit-part"
    
    try:
        with open(tmp_path, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        
        # Atomic replace (overwrites target if it exists)
        os.replace(tmp_path, target)
        
        return {
            "file": filename,
            "path": str(target),
            "bytes": len(data),
            "replaced": existed
        }
    except Exception:
        # Clean up temp file on error
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
