# The missing shutdown order

A job needs seven seconds. Five remain. The release team reserves two seconds for shutdown, then operations issues a service-wide order. **Can the same 18 records still tell us how long the job may run?**

Run the [offline comparison](context_pair.py) with Python 3.12. It prints the two orders, their shared position, the prompt hashes and the allocation in seconds. A JSON `null` means HOLD.

```sh
python3 -B context_pair.py
python3 -B -m unittest discover -s change_tests -p test_context_pair.py
```

| View | Records per prompt | ENFORCE | WAIVE | Prompt bytes |
| --- | ---: | ---: | ---: | --- |
| Original lookup | 18 | HOLD | HOLD | Identical |
| Full history | 7,169 | 3 seconds | 5 seconds | Different |
| Lookup including directives | 19 | 3 seconds | 5 seconds | Different |

## Follow the decision

Start with the [7,168-record history](HISTORY_TRIAL.md), seed 71. Build B969924 leads to the rural service in Summit under the coral plan. The team merged B, granting five seconds. Bulletin N140770 reverses that choice to C, leaving three seconds for work and two for shutdown.

Each copy gets one new record, D00001, at position 3,585. It applies to all rural service jobs and carries no ticket or transfer number. **ENFORCE** honors the sealed result. **WAIVE** lifts the shutdown reserve. The two histories differ by that one word. The instructions require the entire evidence chain and one unambiguous directive in either case.

The original lookup still collects six records for each of the three builds, including the competing draft. This experiment asks about the window build alone. The extended lookup keeps the same records and adds every directive it finds while scanning the archive. Both lookups scan the full history. The table counts records passed to the reader.

## Check the comparison

The script compares the complete prompts byte for byte before reporting their SHA-256 hashes. It parses each exported prompt independently, following public identifiers and scope fields. It never passes the generator’s answer key to retrieval or the reader.

To inspect the prompts, use this sequence in a fresh directory containing the project. The first comparison should succeed silently. The final diff should show the single changed order and exit with status 1.

```sh
python3 -B context_pair.py --prompt linked --order ENFORCE > linked-a.txt
python3 -B context_pair.py --prompt linked --order WAIVE > linked-b.txt
cmp linked-a.txt linked-b.txt
python3 -B context_pair.py --prompt extended --order ENFORCE > extended-a.txt
python3 -B context_pair.py --prompt extended --order WAIVE > extended-b.txt
diff -U0 extended-a.txt extended-b.txt
```

Use `--prompt full` for the complete histories. No provider requests run.

The old lookup delivers identical inputs for decisions that require different answers. A reader given only those bytes has no evidence for choosing between them. Full context preserves the change, and one extra record restores the same information once the lookup understands directives. This controlled example measures evidence loss under a specific lookup rule. It provides no live model score or estimate of how often a real project encounters such a change.
