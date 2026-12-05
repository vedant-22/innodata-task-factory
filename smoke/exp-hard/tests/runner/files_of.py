import json
import sys

seen = []
for nodeid in json.load(open(sys.argv[1])):
    f = nodeid.split("::", 1)[0]
    if f not in seen:
        seen.append(f)
print("\n".join(seen))
