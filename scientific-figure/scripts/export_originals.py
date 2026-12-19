"""Create a relocatable, offline copy of the indexed whole figures, outside the skill."""
import argparse
import json
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from urllib.parse import quote

import build_atlas as atlas
from atlas_index import relative_png, verified_image


def _destination(library, out):
    if out.is_symlink() or out.exists():
        raise FileExistsError(f'目标已存在，请指定新目录：{out}')
    out = out.resolve()
    skill = atlas.HOME.resolve()
    release = skill.parent if (skill.parent/'examples'/'check_release.py').is_file() else skill
    if out.is_relative_to(release) or out.is_relative_to(library):
        raise ValueError('请在技能、发布仓库和原始图库之外选择独立的新目录。')
    return out


def _source_list(library):
    # Never read a private atlas, CSV, or an arbitrary sidecar supplied beside an image.
    rows = atlas.catalog()
    planned = []
    seen = set()
    problems = []
    for row in rows:
        rel = relative_png(row)
        if (row['scope'] != '整图' or rel.casefold() in seen
                or not row['links'] or any(not url.startswith('https://') for url in row['links'].values())
                or re.search(r'[/\\:]', row['pdf'])):
            raise ValueError('请检查整图记录和公开来源：' + row['id'])
        seen.add(rel.casefold())
        source = verified_image(library, row)
        if source is None:
            problems.append(row['id'])
            continue
        planned.append((dict(row, path=rel, src=quote(rel, safe='/')), source))
    if problems:
        raise ValueError(f'{len(problems)} 幅原图缺失或与索引摘要不符：' + '、'.join(problems))
    if not planned:
        raise ValueError('索引中没有可导出的整图。')
    return planned


def export_originals(library, out):
    """Write verified PNGs and relative atlas links. Publish no partial destination."""
    library = Path(library).expanduser().resolve(strict=True)
    if not library.is_dir():
        raise NotADirectoryError(library)
    out = _destination(library, Path(out).expanduser())
    planned = _source_list(library)
    rows = [row for row, _ in planned]
    figures = []
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.atlas-', dir=out.parent) as temp:
        stage = Path(temp).resolve()/'originals'
        stage.mkdir()
        for row, source in planned:
            target = (stage/row['path']).resolve()
            if not target.is_relative_to(stage) or target.exists():
                raise ValueError('整图目标路径无效：' + row['id'])
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            # Detect an I/O error or a source replaced after the initial checks.
            if verified_image(stage, row) != target:
                raise ValueError('副本验证失败：' + row['id'])
            item = {k: row[k] for k in ('id', 'name', 'path', 'sha256', 'pdf', 'page', 'fig', 'links')}
            item['bytes'] = target.stat().st_size
            figures.append(item)

        manifest = dict(count=len(figures), image_bytes=sum(i['bytes'] for i in figures),
                        panel_notes=sum(len(r['details']) for r in rows), figures=figures)
        (stage/'originals.json').write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
        (stage/atlas.LEGACY.name).write_bytes(atlas.build(rows).encode('utf8'))
        (stage/'使用说明.txt').write_text(
            f'科研图件选型图谱 · 离线整图库\n\n'
            f'用浏览器打开「{atlas.LEGACY.name}」，可离线查阅 {len(rows)} 幅论文整图和 '
            f'{manifest["panel_notes"]} 条局部笔记。点选 1–3 幅图即可对照并生成绘图提示词。\n'
            '移动时请保留整个文件夹与内部文件名。此目录可以直接用作 scientific-figure 的 '
            '--library 路径，也可在分享版图谱中选择“关联本地原图”并选中整个目录。\n'
            'originals.json 记录图号、来源、页码和原图校验值。仅打开外部论文链接时需要联网。\n\n'
            '图件的权利归各自权利人。仅在具备相应授权的范围内使用或分享。'
            '公开发布或复用前请逐图核对许可、来源及署名要求。目录不含论文 PDF。\n',
            encoding='utf8')
        if out.exists() or out.is_symlink():
            raise FileExistsError(out)
        stage.rename(out)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library', required=True, type=Path, help='已收录的论文 PNG 原图目录')
    parser.add_argument('--out', required=True, type=Path, help='发布仓库和原图库以外的新目录')
    args = parser.parse_args()
    try:
        manifest = export_originals(args.library, args.out)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(args.out.expanduser().resolve()/atlas.LEGACY.name)
    print(manifest['count'], '幅整图，', manifest['image_bytes'], '字节。仅在有权时分享。')


if __name__ == '__main__':
    main()
