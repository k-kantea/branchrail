# Changelog

The changes of each version of Branchrail, newest first. The format follows [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and the version numbers follow [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

While the version number begins with 0, the format of the records may change. A version that changes the format of the records begins its section with a "Migrating the records" heading and gives the command to run.

## [0.1.1] - 2026-12-08

### Fixed

- When the records folder could not be written, `now`, `build` and the commands that change the records waited 90 seconds and then said "Another command has held the lock". They now say at once that the folder cannot be written. The commands that change the records point to `--read-only` for reading the records only
- While another command wrote the records, `now` and `build` waited up to 90 seconds to make the map again. The map is now written under a lock of its own, apart from the records, and is made again without waiting. `now` and `show` no longer wait either when they read the rest of a command that stopped partway: they show the records with the rest written
- A map left open in a browser showed "A new map is ready" every minute, for a map that differed only in the time it was made. It now shows it only when what the map shows has changed
- Other files and folders put in the records folder (for example, another project made inside it) went into the backup of the records. Only the record files (`config.toml`, `goal.md`, `items/`, `sessions/`, `steps/`, `.gitignore`) go into it now
- After `goal --sort` had sorted every open branch, "what to do next" of the item of the decision still said to sort the open branches. It is now rewritten to say that the sorting is done and what is left, and the command that finishes the item of the decision is printed
- The description of the commands said that `build` does not change the records, but it writes the rest of a command that stopped partway. The description now says so

## [0.1.0] - 2026-12-08

First public release.

[0.1.1]: https://github.com/k-kantea/branchrail/releases/tag/v0.1.1
[0.1.0]: https://github.com/k-kantea/branchrail/releases/tag/v0.1.0
