# Step 1: Prepare

## Purpose

Before you start building, decide the location, the goal and the rules. This keeps you from getting lost later over "where is what" and "what is this for".

## Approach

- Decide the location first. If you move a folder later, you have to fix tool settings and links too
- Write the goal in 1 sentence. If it does not fit in 1 sentence, split the project
- Write what you will not do as well. This keeps the scope from growing along the way
- Write roughly, as far as you know, what you want to decide in the design. While the shape of what to build is not settled, do not fix how many things to decide or when the design ends
- Keep the rules short. They are read every time, so long rules stop being followed
- Write rules as what you want done. The attention of the AI goes to the words that are written. Keep "do not" rules to things that are important and must not happen again

## What to do

1. If `init` has not run yet, confirm with the user the location (under which folder), the name, and whether to start git. If the folder already has a rules document, read it first
2. If the records folder does not exist yet, run `init`. It creates the records folder and the 4 steps
3. Write the goal in 1 sentence and get the user's approval
4. For each of the 4 steps, write its purpose in this project in 1 sentence. For the design step, also list what you want to decide in the design
5. Write the rules to follow in AGENTS.md or CLAUDE.md (up to 20 lines)

## Done when

- The records folder and the goal document exist
- The 4 steps have their purposes written
- There is a record that the user approved the goal (written with `decide`)

## Passed on to the next step

The goal, what you will not do, and the rules
