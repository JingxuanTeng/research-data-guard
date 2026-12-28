"""从 GeoNames cities1000.zip 生成供实验中心离线重建的精简快照。"""
import argparse
from decimal import Decimal
import gzip
import hashlib
from pathlib import Path
from zipfile import ZipFile


def project(archive: Path) -> bytes:
    seen = set()
    output = bytearray()
    with ZipFile(archive) as z, z.open("cities1000.txt") as src:
        for line in src:
            fields = line.decode("utf-8").rstrip("\r\n").split("\t")
            if len(fields) != 19:
                raise ValueError("GeoNames 字段数异常")
            key, country, lat, lon, population = (fields[i] for i in (0, 8, 4, 5, 14))
            if not (key.isdigit() and 0 < int(key) < 2**32 and int(key) not in seen
                    and country.isalpha() and len(country) == 2
                    and population.isdigit() and 0 <= int(population) < 2**32
                    and abs(Decimal(lat)) <= 90 and abs(Decimal(lon)) <= 180
                    and all(Decimal(x).as_tuple().exponent >= -5 for x in (lat, lon))):
                raise ValueError(f"无效或重复的地名记录 {key}")
            seen.add(int(key))
            output.extend(f"{key}\t{country}\t{lat}\t{lon}\t{population}\n".encode("ascii"))
    return bytes(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    data = project(args.archive)
    dest = Path(__file__).resolve().parents[1] / "backend/app/data/cities1000.tsv.gz"
    dest.parent.mkdir(exist_ok=True)
    dest.write_bytes(gzip.compress(data, compresslevel=9, mtime=0))
    print(dest.name, len(data.splitlines()), hashlib.sha256(data).hexdigest(), dest.stat().st_size)
