import struct

from pathlib import Path

from wiithon import WiiIsoReader

from constants import GAME_TITLE, GAME_IDS

###
# General WII iso tools
def inspect_iso(iso):
    with WiiIsoReader(iso) as reader:
        data_part = reader.open_partition(reader.get_data_partition())
        return {
            "game_id":    reader.disc_header.game_id,
            "game_title": reader.disc_header.game_title,
            "files":      data_part.list_files()
        }


def extract_file(iso, file_path, partition = "data"):
    with WiiIsoReader(iso) as reader:
        if partition.lower() == "data":
            part = reader.open_partition(reader.get_data_partition())
        else:
            part = reader.open_partition(reader.get_update_partition())
        return part.read_file(file_path)


def save_file(iso, file_path, output_path):
    data = extract_file(iso, file_path)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, 'wb') as fh:
        fh.write(data)


###
# Rune Factory Frontier Extraction
def is_rff(iso):
    try:
        data  = inspect_iso(iso)
        title = data['game_title']
        g_id  = data['game_id']
        return (title in GAME_TITLE) and (g_id in GAME_IDS.keys())
    except:
        return False


def carve_bin_bat(iso) -> dict[str, bytes]:
    """Extract RUNEFACTORY.dat entries using the RUNEFACTORY.bin index.

    Returns:
        dict[str, bytes]: Archive entry name -> raw file contents.
    """
    bin_data = extract_file(iso, "RUNEFACTORY.bin")
    dat_data = extract_file(iso, "RUNEFACTORY.dat")

    if bin_data[:4] != b"NLCM":
        raise ValueError("Invalid RUNEFACTORY.bin header")

    entry_count = struct.unpack_from(">I", bin_data, 0x0C)[0]

    header_size = 0x36
    entry_size  = 0x10
    expected_size = header_size + entry_count * entry_size

    if len(bin_data) < expected_size:
        raise ValueError(
            f"Index file too small: expected {expected_size}, got {len(bin_data)}"
        )

    files = {}
    for index in range(entry_count):
        entry_offset = header_size + index * entry_size

        size   = struct.unpack_from(">I", bin_data, entry_offset)[0]
        print(size)
        offset = struct.unpack_from(">I", bin_data, entry_offset + 8)[0]

        if offset + size > len(dat_data):
            raise ValueError(
                f"Entry {index} exceeds archive bounds: offset={offset}, size={size}"
            )

        files[f"entry{index}.bin"] = dat_data[offset:offset + size]
    return files

