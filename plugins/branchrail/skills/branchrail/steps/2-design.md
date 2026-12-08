# Step 2: Design

## Purpose

The user and the AI come to the same understanding of what to build. Decide it while looking at mocks and prototypes.

## Approach

- Open wide first, then pare down. Go back to the goal and list as many ways to reach it as you can. Include ways the user has not thought of yet, and ways that do not exist in the world yet
- Treat the options the user named as examples. Think from the goal and add other options
- While the shape of what to build is not settled yet, do not fix the number of things to decide or when the design ends. Go on to build the parts that are decided, look at the result, and come back to the design when needed
- When the user says clearly what to build, or keeps choosing the recommendation and there are few forks left, list the things to decide, when the design ends and how many sessions to spend, tell the user in 1 line, and go ahead
- For things that are hard to decide without seeing them, such as looks, sounds and motion, make a mock for each option and put them side by side
- A mock is something shown in order to decide, and it is thrown away once checked. When you want to grow a mock into the product, ask the user at that point, and once decided, build it on a git branch. From there on, it is the build
- The user looks, chooses and decides. The AI asks with a recommendation and reasons (measured numbers)
- Write "not decided" for what was not decided. The AI does not fill it in silently
- Keep the design document a short summary of what is decided now. Write each decision in the records

## What to do

1. Draw out, with questions, what the user wants and the goal behind it. Ask 1 thing at a time, in a form the user can choose from
2. List the ways to reach the goal widely. Look at similar things, and add the AI's own ideas
3. Pare the list down with the user. Keep each option that was cut, with the reason in 1 line
4. For screens and sounds, make mocks and show them. When it is hard to decide, put 2 or more alternatives side by side (`add --option`)
5. Ask the user about what to decide (`ask`). When it is decided, record it (`decide`, `pick`)
6. Split the build into stages under the build step. Write each done condition in the purpose (`--purpose`)

## Done when

- There is a record that the user approved the design (written with `decide`)
- The build stages are items, and each has its done condition

## Passed on to the next step

The design document, the mocks, and the list of stages
