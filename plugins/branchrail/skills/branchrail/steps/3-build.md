# Step 3: Build

## Purpose

Turn what the design decided into something that works, checking it stage by stage.

## Approach

- Make 1 stage small enough to finish in 1 session. If it does not finish, split the stage
- Read the done condition first, and build only what meets it
- Do not ask the user to check the code. Deliver in a form the user can look at and choose (screens, diagrams, numbers, working things)
- Show completion with evidence. Pass 2 tests: your tests catch what you deliberately broke (broken data or broken code), and give 0 errors on what is not broken
- When there are 2 ways to do it and the AI cannot tell which is better, add 2 alternatives (`add --option`) and try both. For an alternative that does not go well, write the reason in 1 line and drop it. Alternatives may run in parallel
- When building shows that something decided in the design should change, you may go back to the design
- Do not add what is not in the design. If you want to add something, add an item to the design step and ask the user
- When it gets long, close and hand over. Closing takes 1 command

## What to do

1. From "Ready to start" in the output of `now`, choose the 1 to finish in this session (`start`)
2. Build. At each break, report "what was done, what was learned, what to decide next" and stop
3. Pass the tests and record the results as numbers (`set`)
4. Carry over what did not finish (`close`)

## Done when

- Every stage is done with evidence
- No item is left waiting for a decision

## Passed on to the next step

The working thing and the results of the tests
