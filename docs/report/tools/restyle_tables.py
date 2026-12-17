"""Converts boxed tabular tables to the department style (double top rule, header rule, bottom rule, no vertical lines)."""
import re, sys
def fix(body):
    rows = [r for r in re.split(r"(?<=\\\\)", body)]
    out = []
    text = body.replace("\\hline", "").strip()
    # split rows on \\ (keep row text)
    parts = [p.strip() for p in re.split(r"\\\\(?:\[[^\]]*\])?", text) if p.strip()]
    lines = ["\\hline\\hline"]
    for k, p in enumerate(parts):
        lines.append(p + "\\\\" + (" \\hline" if k == 0 or k == len(parts) - 1 else ""))
    return "\n" + "\n".join(lines) + "\n"
for path in sys.argv[1:]:
    s = open(path).read()
    def rep(m):
        spec = m.group(1).replace("|", "")
        return "\\begin{tabular}{" + spec + "}" + fix(m.group(2)) + "\\end{tabular}"
    s, n = re.subn(r"\\begin\{tabular\}\{((?:[^{}]|\{[^{}]*\})*)\}(.*?)\\end\{tabular\}", rep, s, flags=re.S)
    open(path, "w").write(s)
    print(path, n)
