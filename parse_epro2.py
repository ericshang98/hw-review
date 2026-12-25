#!/usr/bin/env python3
"""解析嘉立创 EDA .epro2 / .eprj3 工程文件，按递增 ticket 折叠追加式日志与 null 墓碑，提取权威 BOM、NET 拓扑与引脚映射。

用法: python3 parse_epro2.py <file.epro2 | file.eprj3 | project_dir> <output_dir>
"""
from __future__ import annotations

import glob
import json
import os
import sys
import zipfile
from collections import defaultdict
from typing import Any, Dict, List, Tuple


def _fold_doc_lines(lines: List[str], source_name: str) -> List[Dict[str, Any]]:
    """解析单个 .epru / .esch2 / .epcb2 文本，按文档内的 (type, id) 与递增 (ticket, line_no) 折叠并剔除 null/空墓碑。"""
    docs: List[Dict[str, Any]] = []
    cur_doc: Dict[str, Any] | None = None

    for line_num, raw in enumerate(lines, 1):
        s = raw.strip()
        if not s or "||" not in s:
            continue
        h_str, rest = s.split("||", 1)
        b_str = rest[:-1] if rest.endswith("|") else rest
        try:
            header = json.loads(h_str)
            body = json.loads(b_str) if b_str.strip() else None
        except json.JSONDecodeError:
            continue

        rec_type = str(header.get("type", ""))
        if rec_type == "DOCHEAD":
            if not isinstance(body, dict):
                continue
            cur_doc = {
                "source": source_name,
                "head": body,
                "doc_type": str(body.get("docType", "")),
                "doc_id": str(body.get("uuid", "")),
                "folded": {},
                "order": [],
            }
            docs.append(cur_doc)
        elif cur_doc is not None:
            raw_id = header.get("id")
            key_id = rec_type if (raw_id is None or raw_id == "") else str(raw_id)
            key = (rec_type, key_id)
            tk_raw = header.get("ticket", 0)
            tk = int(tk_raw) if isinstance(tk_raw, (int, float)) else 0
            if key not in cur_doc["folded"]:
                cur_doc["order"].append(key)
                cur_doc["folded"][key] = (tk, line_num, header, body)
            else:
                prev_tk, prev_ln, _, _ = cur_doc["folded"][key]
                if (tk, line_num) >= (prev_tk, prev_ln):
                    cur_doc["folded"][key] = (tk, line_num, header, body)

    return docs


def parse_epru(filepath: str) -> Dict[str, List[Dict[str, Any]]]:
    """解析单个 .epru / .esch2 / .epcb2 文件，返回折叠墓碑后的存活记录（按 type 分组）。"""
    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
        docs = _fold_doc_lines(f.read().splitlines(), os.path.basename(filepath))
    return _docs_to_record_map(docs)


def _docs_to_record_map(docs: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    records: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for d in docs:
        records["DOCHEAD"].append({
            "header": {"type": "DOCHEAD"},
            "body": d["head"],
            "doc_type": d["doc_type"],
            "doc_id": d["doc_id"],
            "source": d["source"],
            "line": 1,
        })
        for key in d["order"]:
            _, ln, header, body = d["folded"][key]
            if not isinstance(body, dict):
                continue
            rec_type = str(header.get("type", ""))
            records[rec_type].append({
                "header": header,
                "body": body,
                "doc_type": d["doc_type"],
                "doc_id": d["doc_id"],
                "source": d["source"],
                "line": ln,
            })
    return records


def load_project_records(input_path: str, extract_dir: str) -> Tuple[Dict[str, Any], Dict[str, List[Dict[str, Any]]]]:
    """支持 .epro2 压缩包（含 .epru 或 v4 .esch2/.epcb2）、.eprj3 文件或工程目录。"""
    proj_meta: Dict[str, Any] = {}
    target_root = input_path

    if os.path.isfile(input_path) and zipfile.is_zipfile(input_path):
        print(f"解压 {input_path} ...")
        with zipfile.ZipFile(input_path, "r") as zf:
            zf.extractall(extract_dir)
        target_root = extract_dir
    elif os.path.isfile(input_path) and input_path.lower().endswith((".eprj3", ".eprj2", ".eprj")):
        try:
            with open(input_path, "r", encoding="utf-8", errors="replace") as f:
                proj_meta = json.load(f)
        except Exception:
            proj_meta = {}
        target_root = os.path.dirname(os.path.abspath(input_path))
    elif os.path.isfile(input_path) and input_path.lower().endswith((".epru", ".esch2", ".epcb2")):
        return {}, parse_epru(input_path)

    p2 = os.path.join(target_root, "project2.json")
    if not proj_meta and os.path.exists(p2):
        with open(p2, "r", encoding="utf-8", errors="replace") as f:
            proj_meta = json.load(f)
    if not proj_meta:
        eprj_files = sorted(glob.glob(os.path.join(target_root, "*.eprj3")))
        if eprj_files:
            try:
                with open(eprj_files[0], "r", encoding="utf-8", errors="replace") as f:
                    proj_meta = json.load(f)
            except Exception:
                proj_meta = {}

    data_files: List[str] = []
    for pat in ("*.epru", "**/*.esch2", "**/*.epcb2"):
        data_files.extend(sorted(glob.glob(os.path.join(target_root, pat), recursive=True)))

    all_docs: List[Dict[str, Any]] = []
    for fp in data_files:
        with open(fp, "r", encoding="utf-8", errors="replace") as f:
            all_docs.extend(_fold_doc_lines(f.read().splitlines(), os.path.relpath(fp, target_root)))
    return proj_meta, _docs_to_record_map(all_docs)


def extract_bom(records: Dict[str, List[Dict[str, Any]]]):
    """从存活 COMPONENT + ATTR 提取权威 EDA BOM（含 MPN、立创料号、阻容值、封装）。"""
    attrs_by_parent: Dict[Tuple[str, str], Dict[str, str]] = defaultdict(dict)
    attrs: List[Dict[str, Any]] = []
    for rec in records.get("ATTR", []):
        body = rec["body"]
        key = str(body.get("key", "") or "")
        val = str(body.get("value", "") or "")
        pid = str(body.get("parentId", "") or "")
        doc_id = str(rec.get("doc_id", ""))
        if pid and key:
            attrs_by_parent[(doc_id, pid)][key] = val
        if key and val:
            attrs.append({
                "key": key,
                "value": val,
                "parent_id": pid,
                "doc_type": rec.get("doc_type", ""),
                "doc_id": doc_id,
                "header_id": rec["header"].get("id", ""),
            })

    components: List[Dict[str, Any]] = []
    for rec in records.get("COMPONENT", []):
        body = rec["body"]
        cid = str(rec["header"].get("id", ""))
        doc_id = str(rec.get("doc_id", ""))
        amap = attrs_by_parent.get((doc_id, cid), {})
        inline_attrs = body.get("attrs", {}) if isinstance(body.get("attrs"), dict) else {}
        des = amap.get("Designator") or str(inline_attrs.get("Designator", "") or "")
        mpn = amap.get("Manufacturer Part") or str(inline_attrs.get("Manufacturer Part", "") or "")
        lcsc = amap.get("Supplier Part") or str(inline_attrs.get("Supplier Part", "") or "")
        name = amap.get("Name") or str(inline_attrs.get("Name", "") or "")
        val = amap.get("Value") or str(inline_attrs.get("Value", "") or "")
        fp = amap.get("FootprintName") or amap.get("Package") or amap.get("Footprint") or ""
        part_id = str(body.get("partId", "") or "")
        if part_id == "pid8a0e77bacb214e":
            continue
        part_name = mpn or name or (part_id.rsplit(".", 1)[0] if "." in part_id else part_id)
        if not des and not part_name:
            continue
        # 过滤图框与网络端口/电源地符号（无位号或无实际器件属性）
        if rec.get("doc_type") == "SCH_PAGE" and not des:
            continue
        components.append({
            "id": cid,
            "designator": des,
            "partId": part_id,
            "part_name": part_name,
            "mpn": mpn,
            "lcsc": lcsc,
            "name": name,
            "value": val,
            "footprint": fp,
            "doc_type": rec.get("doc_type", ""),
            "doc_id": doc_id,
            "source": rec.get("source", ""),
        })

    return components, attrs


def extract_nets(records: Dict[str, List[Dict[str, Any]]]):
    """提取网络拓扑与 PCB PAD_NET 映射。"""
    nets = {}
    for rec in records.get("NET", []):
        body = rec["body"]
        raw_id = str(rec["header"].get("id", ""))
        net_name = body.get("name", body.get("netName", ""))
        if not net_name and raw_id.startswith("["):
            try:
                arr = json.loads(raw_id)
                if isinstance(arr, list) and len(arr) >= 2:
                    net_name = str(arr[1])
            except Exception:
                pass
        if net_name:
            nets[f"{rec.get('doc_id', '')}:{raw_id}"] = {
                "name": net_name,
                "doc_type": rec.get("doc_type", ""),
            }

    pad_nets = []
    for rec in records.get("PAD_NET", []):
        pad_nets.append({
            "id": rec["header"].get("id", ""),
            "body": rec["body"],
            "doc_type": rec.get("doc_type", ""),
            "doc_id": rec.get("doc_id", ""),
        })

    return nets, pad_nets


def main(input_path: str, output_dir: str) -> None:
    os.makedirs(output_dir, exist_ok=True)
    extract_dir = os.path.join(output_dir, "_extracted")
    os.makedirs(extract_dir, exist_ok=True)

    proj, records = load_project_records(input_path, extract_dir)
    if not records:
        print(f"ERROR: 未在 {input_path} 中找到可解析的 .epru / .esch2 / .epcb2 数据")
        sys.exit(1)

    title = proj.get("title") or (proj.get("config", {}) or {}).get("title") or os.path.basename(input_path)
    ver = proj.get("editorVersion") or proj.get("version") or "?"
    print(f"项目: {title}, EDA版本: {ver}")

    print(f"\n{'='*50}\n存活记录类型统计（已折叠墓碑）\n{'='*50}")
    for rtype, recs in sorted(records.items(), key=lambda x: -len(x[1])):
        print(f"  {rtype:20s}: {len(recs):>5d}")

    components, attrs = extract_bom(records)
    sch_components = [c for c in components if c["doc_type"] == "SCH_PAGE" and c["designator"]]
    active_components = sch_components if sch_components else [c for c in components if c["doc_type"] == "PCB" and c["designator"]]
    unique_parts = sorted(set(c["part_name"] for c in active_components if c["part_name"]))

    print(f"\n{'='*50}\nBOM (存活元件: {len(active_components)}, 唯一料号: {len(unique_parts)})\n{'='*50}")
    for part in unique_parts:
        count = sum(1 for c in active_components if c["part_name"] == part)
        print(f"  {part:40s} x{count}")

    designators = sorted(set(c["designator"] for c in active_components if c["designator"] and "?" not in c["designator"]))
    nets, pad_nets = extract_nets(records)
    print(f"\n已标注存活 Designator: {len(designators)} 个 | 网络: {len(nets)} 个 NET, {len(pad_nets)} 个 PAD_NET")

    result_path = os.path.join(output_dir, "parsed_data.json")
    result = {
        "project": proj,
        "record_counts": {k: len(v) for k, v in records.items()},
        "bom_components": active_components,
        "unique_parts": unique_parts,
        "designators": designators,
        "nets": nets,
    }
    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"\n解析结果已保存: {result_path}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(f"Usage: {sys.argv[0]} <file.epro2|file.eprj3|project_dir> <output_dir>")
        sys.exit(1)
    main(sys.argv[1], sys.argv[2])
