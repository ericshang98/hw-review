#!/usr/bin/env python3
"""解析嘉立创 EDA .epro2 工程文件，提取 BOM、NET 拓扑、引脚映射。

用法: python3 parse_epro2.py <file.epro2> <output_dir>
"""
import json, sys, os, zipfile
from collections import defaultdict

def parse_epru(filepath):
    """解析 .epru 文件，返回按 type 分组的记录。"""
    records = defaultdict(list)
    current_doc_type = None
    current_doc_id = None

    with open(filepath, 'r') as f:
        for line_num, line in enumerate(f, 1):
            parts = line.strip().split('||')
            if not parts:
                continue
            try:
                header = json.loads(parts[0].split('|')[0])
                body = json.loads(parts[1].split('|')[0]) if len(parts) > 1 else {}
                rec_type = header.get('type', '')

                if rec_type == 'DOCHEAD':
                    current_doc_type = body.get('docType', '')
                    current_doc_id = body.get('uuid', '')

                records[rec_type].append({
                    'header': header,
                    'body': body,
                    'doc_type': current_doc_type,
                    'doc_id': current_doc_id,
                    'line': line_num
                })
            except (json.JSONDecodeError, IndexError):
                continue

    return records


def extract_bom(records):
    """从 COMPONENT + ATTR 提取 BOM。"""
    components = []
    for rec in records.get('COMPONENT', []):
        part_id = rec['body'].get('partId', '')
        if part_id and part_id != 'pid8a0e77bacb214e':
            components.append({
                'partId': part_id,
                'part_name': part_id.rsplit('.', 1)[0] if '.' in part_id else part_id,
                'doc_type': rec.get('doc_type', ''),
                'doc_id': rec.get('doc_id', ''),
            })

    # 提取 ATTR (Designator, Value 等)
    attrs = []
    for rec in records.get('ATTR', []):
        key = rec['body'].get('key', '')
        value = rec['body'].get('value', '')
        if key and value:
            attrs.append({
                'key': key,
                'value': value,
                'doc_type': rec.get('doc_type', ''),
                'doc_id': rec.get('doc_id', ''),
                'header_id': rec['header'].get('id', ''),
            })

    return components, attrs


def extract_nets(records):
    """提取网络拓扑。"""
    nets = {}
    for rec in records.get('NET', []):
        body = rec['body']
        net_name = body.get('name', body.get('netName', ''))
        net_id = rec['header'].get('id', '')
        if net_name:
            nets[net_id] = {'name': net_name, 'doc_type': rec.get('doc_type', '')}

    pad_nets = []
    for rec in records.get('PAD_NET', []):
        pad_nets.append({
            'body': rec['body'],
            'doc_type': rec.get('doc_type', ''),
            'doc_id': rec.get('doc_id', ''),
        })

    return nets, pad_nets


def main(epro2_path, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    extract_dir = os.path.join(output_dir, '_extracted')
    os.makedirs(extract_dir, exist_ok=True)

    # 解压
    print(f"解压 {epro2_path} ...")
    with zipfile.ZipFile(epro2_path, 'r') as z:
        z.extractall(extract_dir)

    # 读 project2.json
    proj_path = os.path.join(extract_dir, 'project2.json')
    if os.path.exists(proj_path):
        with open(proj_path) as f:
            proj = json.load(f)
        print(f"项目: {proj.get('title', '?')}, EDA版本: {proj.get('editorVersion', '?')}")

    # 找 .epru
    epru_files = [f for f in os.listdir(extract_dir) if f.endswith('.epru')]
    if not epru_files:
        print("ERROR: 没有 .epru 文件"); return
    epru_path = os.path.join(extract_dir, epru_files[0])

    # 解析
    print(f"解析 {epru_files[0]} ({os.path.getsize(epru_path)/1024/1024:.1f} MB)...")
    records = parse_epru(epru_path)

    # === 输出 ===

    # 1. 记录类型统计
    print(f"\n{'='*50}")
    print("记录类型统计")
    print(f"{'='*50}")
    for rtype, recs in sorted(records.items(), key=lambda x: -len(x[1])):
        print(f"  {rtype:20s}: {len(recs):>5d}")

    # 2. 文档结构
    print(f"\n{'='*50}")
    print("文档结构")
    print(f"{'='*50}")
    doc_pages = defaultdict(list)
    for rec in records.get('DOCHEAD', []):
        dt = rec['body'].get('docType', '')
        uuid = rec['body'].get('uuid', '')
        update_time = rec['body'].get('updateTime', 0)
        doc_pages[dt].append({'uuid': uuid, 'updateTime': update_time})
        print(f"  {dt:15s} uuid={uuid[:20]}... updateTime={update_time}")

    # 3. BOM
    components, attrs = extract_bom(records)
    sch_components = [c for c in components if c['doc_type'] == 'SCH_PAGE']
    unique_parts = sorted(set(c['part_name'] for c in sch_components))

    print(f"\n{'='*50}")
    print(f"BOM (原理图元件: {len(sch_components)}, 唯一料号: {len(unique_parts)})")
    print(f"{'='*50}")
    for part in unique_parts:
        count = sum(1 for c in sch_components if c['part_name'] == part)
        print(f"  {part:40s} x{count}")

    # 4. Designator 列表
    designators = [(a['value'], a['doc_type'], a['doc_id'])
                   for a in attrs if a['key'] == 'Designator' and '?' not in a['value']]
    print(f"\n{'='*50}")
    print(f"已标注 Designator ({len(designators)} 个)")
    print(f"{'='*50}")
    for d, dt, did in sorted(set(designators)):
        print(f"  {d}")

    # 5. NET
    nets, pad_nets = extract_nets(records)
    print(f"\n{'='*50}")
    print(f"网络 ({len(nets)} 个 NET, {len(pad_nets)} 个 PAD_NET)")
    print(f"{'='*50}")
    for nid, ninfo in sorted(nets.items(), key=lambda x: x[1]['name']):
        print(f"  {ninfo['name']:30s} ({ninfo['doc_type']})")

    # 6. PAD_NET 连接关系
    print(f"\n{'='*50}")
    print("PAD_NET 连接关系 (前50条)")
    print(f"{'='*50}")
    for pn in pad_nets[:50]:
        body = pn['body']
        print(f"  {json.dumps(body, ensure_ascii=False)[:120]}")

    # 保存完整解析结果为 JSON
    result_path = os.path.join(output_dir, 'parsed_data.json')
    result = {
        'project': proj if os.path.exists(proj_path) else {},
        'record_counts': {k: len(v) for k, v in records.items()},
        'unique_parts': unique_parts,
        'designators': sorted(set(d for d, _, _ in designators)),
        'nets': {k: v for k, v in nets.items()},
    }
    with open(result_path, 'w') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"\n解析结果已保存: {result_path}")


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print(f"Usage: {sys.argv[0]} <file.epro2> <output_dir>")
        sys.exit(1)
    main(sys.argv[1], sys.argv[2])
