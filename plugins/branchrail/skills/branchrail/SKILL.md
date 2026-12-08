---
name: branchrail
description: Runs a project with Branchrail. At the start of a session it prints where the project stands (the goal, the current step, items waiting for a decision, and the handover from the last session), it records what moved forward, and at the end it hands over to the next session. Use it in a project that has a branchrail folder: when starting work, when picking up where the last session left off, and when closing a session at a break.
allowed-tools: Bash(branchrail *) PowerShell(branchrail *)
---

# Branchrail

The user does not check the code. The user looks at artifacts (screens, diagrams, numbers, working things) and chooses. The state of the project is in the records (the `branchrail/` folder), and you read and write it with the `branchrail` commands. Run each `branchrail` command in the form written here, without chaining it to other commands. The user has allowed commands of this form.

## Starting

1. Run `branchrail now` once. If the user typed a branch ID, run `branchrail now <branch ID>`
2. From the output, tell the user briefly where the project stands. If an item waits for a decision, have the user decide it first, with the question and the recommendation in the output. Open artifacts and documents when the user asks for them
3. Work the way the output describes for the current step. Read other documents when you need them, and only the part you need
4. If the last line of the output has a `branchrail start` command, agree with the user on the one thing this session will finish, and start the session. After the session has started, record what the user decided on an item that waits for a decision (`branchrail decide`)

```
branchrail start <session ID> "<title>" "<what this session will finish>"
```

Make the session ID from letters, digits and hyphens (example: `search02`).

In a project that has no records yet, ask the user where to keep the records and what the goal of the project is in one sentence, then run `branchrail init --lang <ja or en> --goal "<the goal in 1 sentence>"` (to keep the records in another folder, add `--records <folder>`) and follow what it prints.

## Closing

At a break in the work, the user decides whether to go on or to close the session. To close, run this.

```
branchrail close --next "<what to do next>" --found "<what was learned>"
```

- Make what did not finish an item (`add`) and carry it over with `--carry <ID>`
- When you stop partway, add `--cut "<reason>"`
- Keep the handover within about 1,500 characters. Write it so that the AI of the next session can start from it alone
- `branchrail now` prints, for each branch, the handover of the session that closed last. Under 400 characters, it prints the one before it too. Keep the handover of a session that only writes records short. What an item taken up later will need (documents to read first, an operation that failed and how you got around it) goes into the "what to do next" of that item (`branchrail edit <ID> --next "<what to do next>"`)

## Recording

Record on the spot each time the work on an item moves forward. When a command stops without writing, run the command that its output shows.

| When | Command |
|---|---|
| Work on an item started | `branchrail set <ID> doing --next "<what to do next>"` |
| An item is done | `branchrail set <ID> done --evidence "<text for the map>" <source file> "<text that is in that file>"` |
| An item is dropped | `branchrail set <ID> dropped --why "<reason>"` |
| Add an item | `branchrail add <parent ID> "<title>" --purpose "<what it is for>"` |
| Add an alternative to compare and choose | `branchrail add <parent ID> "<title>" --option` |
| Ask the user | `branchrail ask <ID> "<question>" "<recommendation and reason>"` |
| Propose to the user an item that is not in the records yet | `branchrail add <parent ID> "<title>" --purpose "<what it is for>" --ask "<question>" "<recommendation and reason>"` |
| The user decided | `branchrail decide <ID> "<what was decided>"`. When the question is not in the records yet, add `--asked "<question>" "<recommendation and reason>"` (the same for `pick`) |
| The user chose an alternative | `branchrail pick <parent ID> "<what was decided>" --keep <ID> --drop <ID>` |
| Change the title, the purpose or what to do next | `branchrail edit <ID> --purpose "<line 1>"` |
| Read an item or a session | `branchrail show <ID>` |

Completion needs evidence (a number and its source). Example:

```
branchrail set A4-1 done --evidence "12 min" docs/bench.md "rebuilt in 12 min 03 s"
```

## Working with the user

- At each break, report briefly "what was done, what was learned, what to decide next", and stop. When the user says you may go ahead with your recommendations, go on without stopping and report at the end
- Put artifact files in `branchrail/artifacts/<item ID>/` and show them to the user. Do not ask the user to check the code
- The commands that change the records and `branchrail now` make the map again. `now` and `close` print where it is in 1 line. End the report at each break, and the report after closing the session, with that line as it was printed. When the user wants to see it, open it with `branchrail build --open`. Draw a diagram in the chat only when the user asks for one
- When a decision is hard, add 2 or more alternatives (`add --option`) and try each. Write the question and your recommendation with `ask`, and when the user has chosen, record it with `pick`
- In a question, write your recommendation and its reason (measured numbers) first

## Reference documents

- How to work in each step: [Prepare](steps/1-prepare.md), [Design](steps/2-design.md), [Build](steps/3-build.md), [Refine](steps/4-refine.md)
- Every argument of the commands, and when a command stops: [Commands](references/commands.md)
- The format of the record files: [Record format](references/records.md)
- When alternatives rewrite the same files, or go on at the same time: [Trying alternatives in separate worktrees](references/worktrees.md)

If you run `branchrail` and the shell reports that the command is not found, run `scripts/branchrail.py` in this skill's folder with Python (3.11 or later) and the same arguments.
