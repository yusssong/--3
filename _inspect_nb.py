import json, sys, pathlib

d = pathlib.Path(r"D:\User\78257\Desktop\model3\20261210")
for name in ["RAG1.ipynb", "RAG2.ipynb", "RAG3.ipynb"]:
    p = d / name
    nb = json.loads(p.read_text(encoding="utf-8"))
    cells = nb.get("cells", [])
    print("=" * 70)
    print(f"{name}  共 {len(cells)} 个 cell")
    print("=" * 70)
    for i, c in enumerate(cells):
        src = "".join(c.get("source", [])).strip()
        if not src:
            continue
        kind = "MD" if c.get("cell_type") == "markdown" else "PY"
        lines = [l for l in src.splitlines() if l.strip()]
        head = lines[0][:120] if lines else ""
        print(f"[{i:02d}][{kind}] {head}")