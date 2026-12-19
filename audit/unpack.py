"""Stage only the ten public inputs. Accept either the original or current archive names."""
import argparse
import hashlib
import re
from pathlib import Path
import zipfile


def stage(archives, output):
    if output.exists():
        raise ValueError('Choose an unused directory, so stale files cannot affect a trial.')
    output.mkdir(parents=True)
    for family in 'UE':
        for n in range(1, 6):
            tid = f'{family}0{n}'
            src = archives / f'{tid}-input.zip'
            expected = src.with_suffix('.zip.sha256').read_text(encoding='utf-8-sig').split()[0]
            with src.open('rb') as stream:
                if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
                    raise ValueError(f'Bad checksum for {src.name}')
            path = output / tid / 'input'
            path.mkdir(parents=True)
            with zipfile.ZipFile(src) as archive:
                for member in archive.infolist():
                    if (member.filename!='input/填写助手.html' and
                        not re.fullmatch(r'input/(?:prompt\.md|report_template\.md|answer_contract\.json|check_midi\.py|draft\.mid|(?:mix|bed|roles|stage|take)\.wav)', member.filename)):
                        raise ValueError(f'Non-input entry: {member.filename}')
                    target = path / Path(member.filename).name
                    with target.open('xb') as f:
                        f.write(archive.read(member))
    print(f'Staged {sum(1 for _ in output.glob("*/input/*"))} input files under {output}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    stage(args.archives, args.destination)
