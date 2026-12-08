# Branchrail

**AI project management framework for vibe coders**

![Claude Code plugin](https://img.shields.io/badge/Claude_Code-plugin-d97757) ![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776ab)

[日本語](README.ja.md)

![Every branch your AI agents start, on one map. 3 panels: the work branches out, the records become one map, compare and choose](assets/overview.webp)

Branchrail shows, on one map, the branches of work that your AI agents keep adding: tasks, their sub-tasks, and alternatives to compare. You don't read the code: you look at the results and choose, and the project moves forward.

## Install

In Claude Code, enter these 2 commands. Python 3.11 or later is required.

```
/plugin marketplace add k-kantea/branchrail
/plugin install branchrail@branchrail
```

When Claude Code asks for the scope of the installation, choose "Install for you (user scope)".

To update to a new version, open `/plugin` in Claude Code, select branchrail on the "Installed" tab, and choose "Update now". To turn on automatic updates, select branchrail on the "Marketplaces" tab. The changes of each version are in the [changelog](plugins/branchrail/CHANGELOG.md).

## Usage

1. Open Claude Code in your project folder and enter `/branchrail`
2. The first time, the AI asks where to keep the records (by default, a `branchrail` folder at the top of your project) and what the goal of the project is (1 sentence)
3. Each time the work moves forward, the AI writes the records, and a script draws the map again. To see the map, ask the AI and it opens in your browser
4. When a decision is needed, the AI tells you where its comparison page is. Compare the options on that page and choose
5. At a break in the work, say "close", and the AI writes a handover. The next time you start with `/branchrail`, the work picks up from there

The flow in a fictional project, from the branches of the work becoming a map to comparing the options and choosing (14 seconds).

![In a fictional project, the branches of the sessions come together on a map, and choosing an option on the comparison page of an item waiting for a decision updates the map](assets/demo.webp)

## Features

- **The branches of the work become 1 map**: each time the records change, a script draws the map again. Branches that did not go well are collapsed
- **Compare the options and choose**: for an item waiting for a decision, the recommendation, the table, the pictures and the sources of the measured values are laid out on 1 page
- **Hand over to the next session**: with 1 run of `branchrail now`, the next session reads the handover written at closing
- **The AI reads as little as it can**: a conversation that does not use Branchrail gets about 130 tokens of it. When you start with `/branchrail`, the AI reads the instructions (about 1,900 tokens) and the status of the project (about 2,500 characters). While you use it, the record commands, their output and the data of comparison pages are added (see "Benchmark" below)
- **Git operations do not lose the records**: even when `git clean -fdx` deletes them, `branchrail restore` brings them back
- **Runs on the Python standard library alone**: it does not connect to the network, and you can open the map on an offline PC

## Why Branchrail

With AI agents, many pieces of work move forward at the same time, in separate worktrees and repositories. Vibe coders, whose main job is not coding, cannot read that code and review it. But they can look at the results (screens, diagrams, numbers) and choose the good ones.

So instead of code review, Branchrail takes the approach of looking at the results and choosing. For that, it provides these 2 things.

- **A map of the work**: 1 map shows how far each branch has come, and where a decision is needed
- **A comparison page for choosing**: for each item waiting for a decision, 1 page lays out the options, a recommendation made in light of the goal of the project, and the measured values with their sources

Scripts make the map and the comparison pages from the records and the data that the AI writes. The AI spends no tokens or context on making the map.

## How it works

| Part | Description |
|---|---|
| 4 steps | Prepare → Design → Build → Refine. Each step has a Markdown file that states its purpose and approach |
| Session | 1 round of work with the AI. Finish 1 thing per session, and hand over to the next session when you close |
| Records | The goal, steps, items and sessions, written in Markdown as 1 file each |
| Map | 1 flow diagram made from the records. Branches are shown as nested frames, and branches that did not go well are collapsed |
| Comparison page | 1 page that puts options side by side for a decision. From data that the AI writes, the scripts lay out the recommendation, the table, the pictures and the sources of the measured values in a fixed form |
| Scripts | Show where the project stands, record, check, and build the map. They run on the Python standard library alone |

## Benchmark

Measured on the fictional project `examples/demo/` (52 items and 16 sessions). Its records are written in Japanese, so the character counts are those of the Japanese text and of the output in Japanese. Token counts are the estimates that Claude Code shows.

| Metric | Value |
|---|---|
| Loaded into a conversation that does not use Branchrail | about 130 tokens (only the name and description of the skill; no hooks are used) |
| SKILL.md, loaded when you start with `/branchrail` | about 1,900 tokens (less than a tenth of all the documents in the skill) |
| Output of `branchrail now`, which shows where the project stands | about 2,500 characters (the records total about 11,600 characters) |
| Output of `now` with records grown to 3,334 items and 361 sessions (about 580,000 characters) | about 5,700 characters |
| Output of the commands that write the records (the 121 commands that made the fictional project) | a median of 1 line and 31 characters. 95 of the 121 printed 1 line, and the longest was 352 characters, when a session was closed |
| HTML of the map | about 200,000 characters. The AI neither writes nor reads it: all it reads is the 1 line with the location of the map (25 characters) |
| Data that the AI writes for a comparison page | 56 lines and about 1,200 characters for 1 item waiting for a decision. A script makes the page. With comparison pages turned off, this is not spent |
| Records removed by `git clean -fdx` and brought back by `branchrail restore` | all 9 files came back with the same contents as before they were removed |

These numbers come from the following design choices.

- **1 command shows where the project stands**: `now` shows the goal, how to work in the current step, the questions waiting for a decision with their recommendations, the handovers, and the items that can be started, all together. The list lines are kept to 2,500 characters in total, and what does not fit is shown only as a count
- **Handovers are kept per branch**: a session that ran at the same time never overwrites the handover of another session. A handover should stay within about 1,500 characters, and one that is a little over is not sent back for a rewrite. Over 3,000 characters, the command that closes the session stops with an error
- **Scripts make the map and the comparison pages**: when a sentence quoted as a measured value is not in its source file, the script stops with an error without making the page
- **Comparison pages can be turned off**: write `comparison_page = false` in `config.toml` in the records folder, and the commands no longer point the AI to a comparison page when a question compares options. The AI compares the options in the conversation, and makes a comparison page only when you ask for one
- **The records folder is kept out of git tracking**: the records stay as they are after `git stash -u`, `git clean -fd` and `git reset --hard`. Each time the records change, a backup of them is saved inside git as commits that belong to no branch. A normal `git push` does not send it
- **Only the Python standard library is used**: The scripts of Branchrail (16 files) do not connect to the network. The map and the comparison pages load nothing from outside sites either, so you can use them on an offline PC

## The 4 steps

| Step | Purpose |
|---|---|
| [Prepare](plugins/branchrail/skills/branchrail/steps/1-prepare.md) | Before you start building, decide the location, the goal and the rules |
| [Design](plugins/branchrail/skills/branchrail/steps/2-design.md) | The user and the AI come to the same understanding of what to build. Decide it while looking at mocks and prototypes |
| [Build](plugins/branchrail/skills/branchrail/steps/3-build.md) | Turn what the design decided into something that works, checking it stage by stage |
| [Refine](plugins/branchrail/skills/branchrail/steps/4-refine.md) | Fix what the user pointed out after actually using it, and finish in a usable state |

## Terms

| Term | Meaning |
|---|---|
| Session | 1 round of work with the AI |
| Step | A phase that proceeds in order toward the goal (Prepare, Design, Build, Refine) |
| Item | Each piece you get when you break the goal down. An item that has children is a "branch" |
| Carry-over | An item that did not finish within a session and was moved to the next |

## License

Branchrail is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE).

- Personal study, hobbies and research, and use at schools, public research organizations, nonprofit organizations and government agencies are free
- Using Branchrail for work at a company, or to build apps or services for sale, requires a commercial license. Please ask on [GitHub Issues](https://github.com/k-kantea/branchrail/issues)
- The maps and comparison pages that Branchrail makes from your records (the HTML files and images of their screens) may be used and shared without the conditions of the license. If you use the code in these files in other software, follow this license
- By sending a pull request, you agree that the author may distribute your changes under both this license and commercial licenses
