You are the adversary of a coding task factory. Below is a feature spec with requirement ids and the
reference implementation that satisfies it. Your job is to test the hidden tests: write plausible wrong
implementations that a hurried engineer might produce.

Write up to {{ max_variants }} variants. Each variant targets exactly one requirement Ri: it keeps every other
requirement working and violates Ri in a realistic way (an off-by-one, a missed case, a wrong precedence,
a check done at the wrong time, a default that is wrong, an edge case ignored). Prefer the requirements
that are most likely to be under-tested. Use a different requirement for each variant when you can.

Express each variant as search and replace edits on the reference implementation (the files after the
reference diff is applied). `search` must be an exact, unique snippet of the current file content
(copy it character for character, including indentation). Keep edits small. Do not break imports or
syntax, and do not touch code unrelated to the feature.

# Spec
{{ instruction }}

# Reference implementation (diff against the original code)
```diff
{{ patch }}
```

# Files after the reference diff is applied (only the changed files)
{{ files }}
