# Comparison page

How to make a page that puts alternatives side by side, for the user to decide. Read it when you ask a question that compares alternatives. You write only the data file; the `branchrail` commands make the page, in the same form in every project.

Contents: 1. When to make one / 2. The flow / 3. How to write the data / 4. Names of the alternatives, and order / 5. Errors, and after the decision

## 1. When to make one

- Make one for a question where the user decides between 2 or more alternatives: a question on an item to choose 1 of, and a question that chooses among alternatives that can be combined
- For a question that decides how a screen, a diagram or a document looks, add a picture of each alternative
- For a question that decides how something sounds or moves, add a sound or a video of each alternative. The user can listen to them and watch them side by side on the page
- A question without alternatives ("may this go into main?") needs only the question and the recommendation of `ask`
- In a project whose settings say `comparison_page = false`, make one when the user asks for it

## 2. The flow

1. Write the data, `comparison.toml`, in the artifacts folder of the item (`branchrail/artifacts/<item ID>/comparison.toml`). Put the pictures in the same folder, or in the folders of the items of the alternatives
2. Run `branchrail ask <ID> "<question>" "<recommendation and reason>"`, with the `question` of the data in the same words (a page belongs to the question in the same words). The command checks the data, makes `comparison.html` in the same folder, and says where it is in 1 line. When the data has an error, it stops without writing the records, and prints the errors, 1 per line (section 5, "Errors, and after the decision")
3. In your report to the user, write the recommendation and its reason (measured numbers) first, and add where the page is
4. When the user has decided, write it with `decide` or `pick`. The page then shows the decision and its date at the top

When you asked before writing the data, write the data with its `question` in the same words as that question, and run `branchrail build`. The page is made with the map.

## 3. How to write the data

Example (a made-up project):

```toml
question = "How should the search results show the part that matches?"
choose = "one"
recommend = "D2-1. Of 20 questions tried, the right document was chosen in 17, more than the 13 of D2-2"
changes_if = "D2-2, if most people read the results on the small screen of a phone"
after = ["Put the chosen alternative into the results screen"]
unchecked = ["Not tried on the screen of a phone"]

[[option]]
name = "Now"
now = true
change = "The results show only the title of each document"

[[option]]
name = "D2-1"
title = "Show the matching part in 2 lines"
item = "D2-1"
recommended = true
change = "Under the title, show the lines before and after the matching part, in 2 lines"
merit = "Also for a document found by other words, the lines around say why it was found"
demerit = "A screen holds 5 results instead of 7"

[[option]]
name = "D2-2"
title = "Color the matching words"
item = "D2-2"
change = "Under the title, show the matching part in 1 line, with the words of the question in color"
merit = "A screen holds 7 results"
demerit = "Other words for the same thing get no color, so it is not clear why a document was found"

[[scene]]
title = "The results for \"travel expenses claim\""
point = "The matching part under each title"

[[scene.image]]
option = "D2-1"
file = "../D2-1/results 2 lines.svg"
note = "The lines around, in 2 lines"
mark = [2, 37, 96, 21]

[[value]]
what = "Questions where the right document was chosen (of 20)"
value = "D2-1: 17, D2-2: 13"
source = "docs/screen-test.md"
quote = "| D2-1 | 17/20 |"
```

Write the fields that come once (`question` to `unchecked`) before the tables (`[[option]]` and the others). In TOML, a field written after a table goes into that table.

| Field | Description | Needed |
|---|---|---|
| `question` | What the user is to decide (1 sentence) | Always |
| `recommend` | The recommended alternative and the reason. Measured numbers first | Always |
| `choose` | `"one"` (choose 1) or `"some"` (they can be combined) | Always |
| `changes_if` | When the recommendation would change | Optional |
| `after`, `unchecked` | The work after the decision, and what was not checked (lists of sentences) | Optional |
| `[[option]]` | An alternative: write `name` and `change`. Mark the current state with `now = true` | 2 or more besides the current state |
| `[[dropped]]` | Alternatives left out before the comparison: `name`, `change`, `why` | Optional |
| `[[term]]` | Terms: `word`, `meaning` | Optional |
| `[[scene]]` | Screens compared: `title` and `point` (what to compare, in 1 sentence). Under it, each `[[scene.image]]` has `option` (the `name` of an alternative), `file` (the path relative to the artifacts folder), `note` and `mark` | Optional |
| `[[link]]` | Prototypes and documents: `text`, `file` (the path relative to the artifacts folder, or an address that starts with `http`. A query or a fragment may follow the path) | Optional |
| `[[value]]` | Measured values: `what`, `value`, `source` (the source file, looked for as the evidence of a finished item is) and `quote` (text that is in the source) | Optional |

Give the alternatives (`[[option]]`) other than the current state `title`, `merit` and `demerit`, and the recommended one `recommended = true`. With `choose = "one"`, recommend 1 alternative. Do not recommend the current state. When the records have an item for the alternative, write its ID in `item`. The page then shows the status of that item.

The `file` of a `[[scene.image]]` may be a picture, or one of the sounds and videos below. They are told apart by the extension, in capitals or not. Sounds and videos play on the page. A `mark` is a line around what to compare: left, top, width and height, as % of the picture. Put a mark on pictures and videos only.

| Kind | Extensions |
|---|---|
| Sound | `.wav`, `.mp3`, `.ogg`, `.oga`, `.opus`, `.m4a`, `.aac`, `.flac` |
| Video | `.mp4`, `.m4v`, `.webm`, `.ogv`, `.mov` |

After the path in `file`, the rest of an address may follow: a query (`?tab=2&size=s`) and a fragment (`#top`, or the second a video starts at, `#t=5`). Whether the file is there is checked on the part before the first `?` or `#`, and the link on the page keeps the whole address. If a file with the whole name, `#` included, exists, that file is used.

## 4. Names of the alternatives, and order

- Name the alternatives like "A" or "D2-1". Call the current state "Now"
- Put the pictures in the order: now, the recommended alternative, the others. Put a `mark` around what to compare
- Decide 1 question on 1 page. When the alternatives can be combined, use `choose = "some"`, and have the user decide for each alternative whether it goes in

## 5. Errors, and after the decision

- `ask` stops when the data has an error. The usual errors: a needed field is missing, a field name is misspelled, the number of recommended alternatives, a picture, sound or video file that is not there, a mark that goes out of its picture, a mark on a sound, text that is not in its source. Correct the data, and run `ask` again
- While the item waits for a decision, `check` shows the same errors as warnings (when a source file was changed later, for example)
- The page is made again each time the map is. After the user has decided, the sources are not looked up again: the page keeps the values of the time of the question
- For an item that waits for a decision, the line of `now` says where the page is. When the data has errors and no page can be made, it says that the data has errors in place of where the page is (`check` shows them)
- When items that wait for a decision have data, `build` prints 1 line for each after the line of the map: where the page is when it was made, or that the data has errors
- When the data gets an error before the user decides, the page gives way to a short page that shows no comparison, when the map is made again. The same goes for data before the question. The short page says that the data has errors, lists them (in the words of `check`), and gives the words to tell the AI (asking it to correct the errors that branchrail check finds). When the data is corrected, the comparison is back when the map is made again. The page made after the user has decided stays as it is
