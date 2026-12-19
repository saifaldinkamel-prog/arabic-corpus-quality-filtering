import json
import sys

kind, path = sys.argv[1:3]
d = json.load(open(path, encoding="utf-8"))
if kind == "stats":
    print(f"lines            {d['documents_nonempty_lines']:>14,}")
    print(f"characters       {d['total_characters']:>14,}")
    print(f"mean length      {d['avg_chars_per_doc']:>14}")
    for k, v in d["quality_filter"]["pass_rate"].items():
        print(f"{k:<16} {v:>14.2%}")
    print(f"runtime          {d['runtime_seconds']:>12} s")
else:
    print(f"{d['sample_lines']:,} lines, {d['test_size']:,} for testing")
    print(f"{'model':<30}{'F1':>8}{'ROC-AUC':>10}")
    for k, v in d["results"].items():
        print(f"{k:<30}{v['f1']:>8.4f}{v['roc_auc']:>10.4f}")
