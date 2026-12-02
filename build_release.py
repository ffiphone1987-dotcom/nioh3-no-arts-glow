"""Rebuild the v1.4 Final Nexus release from a supported Steam installation."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import zlib


ROOT = Path(__file__).resolve().parent
RELEASE_NAME = 'Nioh 3 - No Arts Glow or Trail v1.4 Final.zip'
RELEASE_SHA256 = '249faa65112e40eef2940a0d2788c85892677965108957754a61ab872998b0da'
STOCK_ARCHIVE = '9b1ca4d7fcf317d3fec73bef5098bd146499dc11034bf412b4baa5b43edba2ad'
PATCHED_ARCHIVE = '6152da7d9b85d58ea92cbace36605a37e29dd659bc932e75d58f2acdd7bd64c3'
ORDER_SHA256 = 'd7e60a8e3b157f142df16dd122739a12229bb275ee38b90f66732c5207ee21cf'
LOAD_INFO_SHA256 = '19e63893b8a2d9f2fb4e862dc6f131a07149c879bbc3b7af665bdf87ab56c579'
UPGRADE_ARCHIVES = [
    '6f9d8de06d2b5a82c84c65fd904a7c04164779595e8c62fe842c7902f161a1e5',
    '6ada1b05af7c49b31f1aed8b038ae7c3fdec7b731c93bda9569002c6a210438e',
]
STOCK_COLOR = 'd48137489e68c73437da8782519614aac423f35571aae8af289300874c85f1cd'
STOCK_EFFECTS = '3c6b9d38bcf7f74dfcaf512085e61df9b18a15b69ed3f80980d300789688636c'
COLOR_OFFSET, COLOR_SIZE = 3211264, 928
EFFECT_OFFSET, EFFECT_STORED_SIZE, EFFECT_SIZE = 3727360, 66944, 455424
COLOR_ROW_SIZE, EFFECT_ROW_SIZE = 40, 0x68
COLOR_ID_FIELD, ARTS_COLOR_ID = 32, 0xed39

# Maps visual effect IDs to the expected stock render asset references.
ARTS_EFFECTS = {
    # Weapon and hand trails
    0x2e18: 0x263e2f02, 0x2e19: 0xba23c85e, 0x2e1a: 0x9a7d6761,
    0x2e1b: 0x2e6300bd, 0x2e1c: 0x0ebc9fc0, 0x2e1d: 0xa2a2391c,
    0x2e22: 0x1ec7d693, 0x2e27: 0xe68bc894, 0x2e4a: 0x9c5cfd44,
    0x2e72: 0xbb23418d,
    # Lingering hit particles
    0x296c: 0x0ce22ea0, 0x2976: 0xb55e33f7,
    # Arts-ready glow variants
    0x2e2c: 0x37b6591d, 0x2e2e: 0x99fd7aa2, 0x2e30: 0xb7f15cb9,
    0x2e31: 0x8b921dff, 0x2e33: 0x0aca1ffc, 0x2e35: 0x7f839ace,
    0x2e37: 0x95242481, 0x2e38: 0x5e251bc2, 0x2e3b: 0x0399ac47,
    0x2e3c: 0xcc9aa388, 0x2e40: 0xb1f937a0, 0x2e41: 0x7afa2ee1,
    # Extra Arts trails on dual swords and fists
    0x2e74: 0x55c4040e, 0x2e54: 0xf40b180b,
}

# Keep the published ZIP entry metadata so builds do not depend on file mtimes.
ZIP_ENTRIES = (
    ('Archive patch.json', (2026, 12, 1, 17, 22, 8), 25165824),
    ('Install or remove.cmd', (2026, 12, 1, 10, 37, 46), 2180972544),
    ('Install or remove.ps1', (2026, 12, 1, 16, 56, 30), 2176188416),
    ('Read me.txt', (2026, 12, 1, 17, 21, 50), 2176188416),
)


def digest(data):
    return sha256(data).hexdigest()


def read_stock_archive(game_dir):
    root = game_dir / 'archive'
    if not (game_dir / 'Nioh3.exe').is_file():
        raise ValueError('Pass the folder containing Nioh3.exe.')
    archive = (root / 'archive_03.bin').read_bytes()
    if digest(archive) in [PATCHED_ARCHIVE, *UPGRADE_ARCHIVES]:
        archive = (root / 'archive_03.bin.no-arts-v1.5.original').read_bytes()
    if digest(archive) != STOCK_ARCHIVE:
        raise ValueError('archive_03.bin does not match Steam build 25297068.')
    for name, expected in (('lfm_order_03.bin', ORDER_SHA256), ('load_inf_03.bin', LOAD_INFO_SHA256)):
        if digest((root / name).read_bytes()) != expected:
            raise ValueError(f'Unexpected archive index {name}.')
    return archive


def effect_chunks(archive):
    offset = EFFECT_OFFSET
    end = offset + EFFECT_STORED_SIZE
    while offset < end:
        header, = struct.unpack_from('<I', archive, offset)
        if header & ~0x7fff != 0x8000:
            raise ValueError('Unexpected effect compression header.')
        size = header & 0x7fff
        span = (size + 19) & ~15
        if offset + span > end:
            raise ValueError('A compressed chunk exceeds the effect entry.')
        data = zlib.decompress(archive[offset + 4:offset + 4 + size])
        yield offset, span, data
        offset += span


def compress_chunk(data, span):
    # The archive's chunk boundaries are fixed. Complete the zlib stream with
    # empty DEFLATE blocks so the new stream fits the stock aligned span.
    compressor = zlib.compressobj(level=9)
    prefix = compressor.compress(data) + compressor.flush(zlib.Z_SYNC_FLUSH)
    trailer = b'\x01\x00\x00\xff\xff' + struct.pack('>I', zlib.adler32(data))
    empty_count = (span - 4 - len(prefix) - len(trailer)) // 5
    if empty_count < 0:
        raise ValueError('Replacement cannot fit its original chunk.')
    stream = prefix + b'\x00\x00\x00\xff\xff' * empty_count + trailer
    if (len(stream) + 19) & ~15 != span or zlib.decompress(stream) != data:
        raise ValueError('Replacement failed the compression round-trip.')
    return (struct.pack('<I', 0x8000 | len(stream)) + stream).ljust(span, b'\0')


def patch_weapon_color(original):
    if digest(original) != STOCK_COLOR:
        raise ValueError('Unexpected stock weapon-color table.')
    patched = bytearray(original)
    arts_rows = []
    for offset in range(8, len(original), COLOR_ROW_SIZE):
        id_, = struct.unpack_from('<H', original, offset + COLOR_ID_FIELD)
        if id_ == ARTS_COLOR_ID:
            arts_rows.append(offset)
    if len(arts_rows) != 1:
        raise ValueError('Expected one Arts weapon-color record.')
    offset = arts_rows[0]
    neutral = bytearray(COLOR_ROW_SIZE)
    struct.pack_into('<H', neutral, COLOR_ID_FIELD, ARTS_COLOR_ID)
    patched[offset:offset + COLOR_ROW_SIZE] = neutral
    return bytes(patched)


def patch_effects(original):
    if len(original) != EFFECT_SIZE or digest(original) != STOCK_EFFECTS:
        raise ValueError('Unexpected stock effects table.')
    patched = bytearray(original)
    remaining = dict(ARTS_EFFECTS)
    for offset in range(8, len(original), EFFECT_ROW_SIZE):
        id_, asset = struct.unpack_from('<II', original, offset)
        if id_ in remaining:
            if asset != remaining.pop(id_):
                raise ValueError(f'Unexpected render asset for effect {id_:04x}.')
            struct.pack_into('<I', patched, offset + 4, 0)
    if remaining:
        raise ValueError('Some targeted Arts effect records are missing.')
    return bytes(patched)


def build_manifest(stock):
    stock_chunks = list(effect_chunks(stock))
    color = patch_weapon_color(stock[COLOR_OFFSET:COLOR_OFFSET + COLOR_SIZE])
    effects = patch_effects(b''.join(data for _, _, data in stock_chunks))
    result = bytearray(stock)
    ranges = []

    def replace(offset, data):
        result[offset:offset + len(data)] = data
        ranges.append({'offset': offset, 'payload': data.hex()})

    replace(COLOR_OFFSET, color)
    cursor = 0
    for offset, span, data in stock_chunks:
        replacement = effects[cursor:cursor + len(data)]
        if replacement != data:
            replace(offset, compress_chunk(replacement, span))
        cursor += len(data)
    if b''.join(data for _, _, data in effect_chunks(result)) != effects:
        raise ValueError('The patched effects did not round-trip.')
    if digest(result) != PATCHED_ARCHIVE:
        raise ValueError(f'The reconstructed archive differs from the release. zlib {zlib.ZLIB_RUNTIME_VERSION} was used.')

    return {
        'version': '1.4 Final',
        'build': '25297068',
        'original': STOCK_ARCHIVE,
        'patched': PATCHED_ARCHIVE,
        'order': ORDER_SHA256,
        'loadInfo': LOAD_INFO_SHA256,
        'ranges': ranges,
        'upgrade': UPGRADE_ARCHIVES,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game-dir', required=True, type=Path)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist' / RELEASE_NAME)
    args = parser.parse_args()

    manifest = json.dumps(build_manifest(read_stock_archive(args.game_dir)), separators=(',', ':')).encode()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.output, 'x') as release:
        for name, timestamp, attributes in ZIP_ENTRIES:
            data = manifest if name == 'Archive patch.json' else (ROOT / 'installer' / name).read_bytes()
            entry = ZipInfo(name, timestamp)
            entry.compress_type = ZIP_DEFLATED
            entry.create_system = 0
            entry.external_attr = attributes
            release.writestr(entry, data)
    with ZipFile(args.output) as release:
        if release.testzip() is not None:
            raise ValueError('Output ZIP failed CRC verification.')
    checksum = digest(args.output.read_bytes())
    print(f'{checksum}  {args.output}')
    if checksum != RELEASE_SHA256:
        raise ValueError(f'ZIP bytes differ from the upload. zlib {zlib.ZLIB_RUNTIME_VERSION} was used.')
    print('Exact match to the v1.4 Final upload.')


if __name__ == '__main__':
    main()
