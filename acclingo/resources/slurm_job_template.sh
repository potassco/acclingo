#!/usr/bin/env bash
#SBATCH --job-name=acclingo
#SBATCH --output={{STDOUT_LOG}}
#SBATCH --error={{STDERR_LOG}}

set -euo pipefail

{{ACCLINGO_COMMAND}}