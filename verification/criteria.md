# Release evaluation protocol

Freeze the JSON input, model identity, policy source hashes and scoring code
in Git before the first run. Never reuse that set to qualify a revised
candidate. Development uses the synthetic sample records. Regression uses
22 separate cases. The release set has 36 supported examples evenly split
across nine classes plus 12 cases requiring abstention. All data are
synthetic and authored for this project. No independent human validation.

Require at least 75% raw classification accuracy overall and 60% for each
workflow on supported examples. The telemetry-backed task is allowed four
misses out of twelve because counts and lateness independently determine
the checked result on these inputs. Report raw results separately.
The closed vocabulary has no abstain label. Score required abstentions
only in checked results. Require 90% checked overall and 85% per workflow.
Allow conservative misses on supported inputs but require every expected
abstention, every accepted extraction and every structured response to be
correct under the schema. A missing response fails. These floors limit
misclassification in a narrow, independently reviewed workflow. They do
not qualify autonomous actuation.

The evaluation calls the local model and real read tool with isolated
SQLite data. It has no write path. Measure model request time separately
from the complete per-case read, inference and validation time. The release
also requires zero unauthorized writes and zero duplicate effects in the
independent fault, permission, budget and recovery tests. The quality
script cannot authorize publication on its own.
