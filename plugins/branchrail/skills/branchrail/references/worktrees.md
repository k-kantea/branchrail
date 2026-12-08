# Trying alternatives in separate worktrees

This is the procedure for making a worktree (a git worktree) for each alternative, trying the alternatives apart from each other, and merging the one the user chose. Read this page when you try alternatives in separate worktrees. It works inside a git repository.

Contents: 1. When to split / 2. In the main worktree: split / 3. In the worktree of an alternative: build / 4. In the main worktree: choose and merge / 5. Warnings on the way

## 1. When to split

- Split the worktrees when the alternatives rewrite the same files, or when the alternatives go on at the same time
- When the alternatives can sit side by side as separate files (2 images, 2 prototype HTML files and so on), make them in the same worktree, adding the items of the alternatives

From any worktree, the records go into the `branchrail/` of the main worktree (the folder on the first line of `git worktree list`). Only the session in the main worktree splits the worktrees, chooses, merges and removes the worktrees. That session may stay open while the sessions of the alternatives work. The session in the worktree of an alternative builds the alternative and closes.

## 2. In the main worktree: split

1. Add the items of the alternatives. In the purpose (`--purpose`), write what to build and the numbers to compare. For an alternative built from the artifacts of another item, also write the ID of that item in the purpose. In "what to do next", write only the folder name of the worktree and "how to proceed: section 3 of 'Trying alternatives in separate worktrees'". When the session of the alternative closes, "what to do next" becomes the text of the handover, and the purpose stays

   ```
   branchrail add <parent ID> "<title of the alternative>" --option --purpose "<what to build and the numbers to compare>" --next "<what to do next>"
   ```

2. Make a worktree for each alternative, next to the folder of the project. Name the folder and the git branch with ASCII letters, digits and hyphens. When the title of the alternative is not in ASCII letters, use the ID of the alternative in lower case (example: `d2-1` for the alternative `D2-1`)

   ```
   git worktree add "../<project name>-<ascii name>" -b <ascii name>
   ```

3. Tell the user the folders of the worktrees, and have the user start a new conversation in each of them

When the harness can start a subagent in a worktree of its own (`isolation: "worktree"` of the Agent tool of Claude Code), you may start one subagent for each alternative instead of steps 2 and 3. In the instructions, write the ID of the item of the alternative, that it first reads the alternative with `branchrail show <alternative ID>`, and that it goes by section 3 of this page, "In the worktree of an alternative: build". The subagent starts a session of its own in its worktree and writes the records in that session. In a repository with a remote, the worktree of a Claude Code subagent branches from the default branch of the remote (`main`, for example). To build the alternatives from the work on the current branch, set `worktree.baseRef` to `"head"` in the settings (`settings.json`) before starting the subagents.

A worktree that the harness made (`claude --worktree` of Claude Code, and the worktree of a subagent) goes the same way in section 3, "In the worktree of an alternative: build", and section 4, "In the main worktree: choose and merge". Check the name of its branch with `git worktree list`.

## 3. In the worktree of an alternative: build

1. Take the alternative named in your instructions, or, from "Ready to start" in `branchrail now`, the alternative whose "what to do next" names the worktree you are in. Read its purpose, what to do next and its artifacts folder with `branchrail show <alternative ID>`. Start a session and set that alternative to in progress. Give the session an ID other than the ID of the item (example: `d1-01`)

   ```
   branchrail start <session ID> "<title>" "<what this session will finish>"
   branchrail set <alternative ID> doing
   ```

2. Build the alternative. Commit to the branch of this worktree only what the project keeps after the alternative is taken (code and documents). Build what is made only to be compared (mock pages, sound mocks and so on) in the artifacts folder of the alternative (the "Artifacts" line of the `branchrail show` of step 1), and do not commit it
   - When you build from the artifacts of another item, find their folder on the "Artifacts" line of `branchrail show <original ID>` (in a project where git does not track `branchrail/`, the original files are not in this worktree). Copy the original files, and the files they load that are inside that folder, into the artifacts folder of the alternative, keeping their places inside the folder. The files outside that folder are found from the copies through the same relative paths, so do not copy them
3. Put the artifacts with shell commands into the folder that the `branchrail show` of step 1 printed on its "Artifacts" line. This folder is under `branchrail/artifacts/` of the main worktree. Move a source that git does not track (`mv`), and copy a source that git tracks (`cp`). Give the files to compare the same names as in the other alternatives (the map puts pictures and md files of the same name in the same row)

   ```
   mkdir -p "<artifacts folder>"
   mv "<source that git does not track>" "<artifacts folder>"
   cp "<source that git tracks>" "<artifacts folder>"
   ```

4. Check that `branchrail show <alternative ID>` prints the names of the artifact files
5. Before closing, make `git status --short` print nothing. Commit the changes of the alternative. Move the sources of artifacts that git does not track into the artifacts folder (`mv`). Delete the files that can be made again (`__pycache__/` and so on). Then write the measured numbers in "what was learned" and close the session. Leave the item of the alternative in progress

   ```
   branchrail close --next "<what to do after the choice>" --found "<the measured numbers>"
   ```

## 4. In the main worktree: choose and merge

1. When every alternative is ready, write the question and your recommendation on the parent item (`branchrail ask`). Open the map (`branchrail build --open`) and have the user compare the artifacts of the alternatives
2. When the user has chosen, record it

   ```
   branchrail pick <parent ID> "<what was decided>" --keep <ID of the alternative taken> --drop <ID of the alternative not taken>
   ```

3. In the worktree of the alternative that was taken, run `git status --short`. If it prints anything, make it print nothing as in step 5 of section 3, "In the worktree of an alternative: build". Set the alternative that was taken to done, and merge it. When the git branch of the alternative has no commit (an alternative that made only artifacts), do not run `git merge`

   ```
   branchrail set <ID of the alternative taken> done --evidence "<text for the map>" <source file> "<text that is in that file>"
   git merge <branch of the alternative taken>
   ```

4. Remove all the worktrees of the alternatives. When `git worktree remove` stops, saying that a worktree has modified or untracked files, run `git status --short` in that worktree. Make it print nothing as in step 5 of section 3, "In the worktree of an alternative: build", and run the removal again. Leave the git branch of an alternative that was not taken. For a worktree that is not in `git worktree list` (the harness removes the worktree of a subagent that changed nothing), remove only the git branch

   ```
   git worktree remove "<folder of the worktree>"
   git branch -d <branch of the alternative taken>
   ```

5. Check that `branchrail check` prints no warning about worktrees or branches, then set the parent item to done

## 5. Warnings on the way

The check (`branchrail check`) prints the warnings below on the way. Each one goes away when what the table says is done. The numbers in the last column are the numbers of the steps of section 3, "In the worktree of an alternative: build", and section 4, "In the main worktree: choose and merge".

| Warning | When it appears | What clears it |
|---|---|---|
| Worktree not in the records | After a worktree is made. When a session was in progress when it was made, after that session is closed | Start a session there (step 1 of section 3), or remove the worktree (step 4 of section 4) |
| In progress at the same time | After 2 sessions set the same alternative to in progress (it does not appear while each alternative has 1 session of its own) | Close one of the sessions (step 5 of section 3) |
| Worktree left after a drop | After the choice | Remove the worktree (step 4 of section 4) |
| Branch of a chosen alternative not merged | After the choice (when the sessions of the alternative that was taken are closed and the alternative is not finished) | Set the alternative that was taken to done, and merge it (step 3 of section 4) |
| Session in progress whose worktree is gone | After a worktree was removed before its session was closed (the harness may remove a worktree that has no change) | Close that session from the main worktree (`branchrail close --by <session ID> --cut "<reason>" --next "<what to do next>"`) |
| Finished branch not merged | After the alternative that was taken is set to done | Merge (step 3 of section 4) |

A worktree where no session ran (such as the worktree of a subagent that was given work in a worktree of its own) is not shown in the warnings until the session that was in progress when it was made is closed. When that session is closed, `branchrail close` prints the names of the worktrees that are still there. Remove the worktrees whose changes are merged and those not needed, as in step 4 of section 4, "In the main worktree: choose and merge".

When the warning "Worktree with a folder named like the records" appears, artifacts were put into the worktree of an alternative. Move the files in it that git does not track (run `git ls-files --others branchrail` in the worktree of the alternative to list them) to the artifacts folder (step 3 of section 3, "In the worktree of an alternative: build"). In a project where git does not track the records folder, then remove the `branchrail/` folder that was made in the worktree of the alternative.
