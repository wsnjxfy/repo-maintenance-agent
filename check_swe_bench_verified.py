from datasets import load_dataset
import re
import pandas as pd


def patch_files(patch):
    """Extract files modified by the gold solution patch."""
    files = []

    for line in patch.splitlines():
        match = re.match(r"diff --git a/(.+) b/(.+)", line)

        if match:
            path = match.group(2)
            files.append(path)

    return sorted(set(files))


def is_non_source_file(path):
    """Exclude obvious tests, documentation and metadata."""
    p = path.lower()
    name = p.split("/")[-1]

    return (
        p.startswith("tests/")
        or p.startswith("test/")
        or p.startswith("testing/")
        or "/tests/" in p
        or "/test/" in p
        or name.startswith("test_")
        or name.endswith("_test.py")
        or p.startswith("docs/")
        or "/docs/" in p
        or p.endswith(".md")
        or p.endswith(".rst")
        or p.endswith(".txt")
        or name in {
            "changelog",
            "authors",
            "readme",
            "license",
        }
    )


dataset = load_dataset(
    "SWE-bench/SWE-bench_Verified",
    split="test"
)

rows = []

for task in dataset:
    all_files = patch_files(task["patch"])

    source_files = [
        path for path in all_files
        if not is_non_source_file(path)
    ]

    rows.append({
        "instance_id": task["instance_id"],
        "repo": task["repo"],
        "difficulty": task.get("difficulty"),
        "source_file_count": len(source_files),
        "source_files": " | ".join(source_files),
        "multi_file": 2 <= len(source_files) <= 4,
    })

df = pd.DataFrame(rows)

# 合適的小型multi-file候選
multi_file_candidates = df[
    (df["source_file_count"] >= 2)
    & (df["source_file_count"] <= 4)
].sort_values(
    ["difficulty", "repo", "source_file_count"]
)

# 合適的single-file候選
single_file_candidates = df[
    df["source_file_count"] == 1
].sort_values(
    ["difficulty", "repo"]
)

multi_file_candidates.to_csv(
    "verified_multifile_candidates.csv",
    index=False
)

single_file_candidates.to_csv(
    "verified_singlefile_candidates.csv",
    index=False
)

print("Multi-file candidates:", len(multi_file_candidates))
print(
    multi_file_candidates[
        [
            "instance_id",
            "repo",
            "difficulty",
            "source_file_count",
            "source_files",
        ]
    ].to_string(index=False)
)