"""Texts shown to people, in English and Japanese.

Record files always use the same English words (status values, headings).
What people see is written in the language set by `lang` in the settings.
"""
from __future__ import annotations

import locale
import os
import sys

STATUS_LABEL = {
    "en": {"todo": "To do", "doing": "In progress", "done": "Done",
           "dropped": "Dropped", "ask": "Needs decision", "hold": "On hold"},
    "ja": {"todo": "未着手", "doing": "進行中", "done": "完了",
           "dropped": "中止", "ask": "判断待ち", "hold": "保留"},
}



def status_label(status: str, lang: str, named: dict[str, str]) -> str:
    """What people see for a status: the name in the settings (`[status]`) first, then the usual name."""
    return named.get(status) or STATUS_LABEL[lang].get(status) or status


UI = {
    "en": {"error": "error", "warning": "warning",
           "summary": "Errors: {errors}. Warnings: {warnings}. (Items: {items}. Sessions: {sessions}.{changed})",
           "summary-changed": " Evidence lines whose source changed after they were written: {count}.",
           "no-records": "No records folder here: {path}"},
    "ja": {"error": "エラー", "warning": "警告",
           "summary": "エラー {errors}・警告 {warnings}（項目 {items}・セッション {sessions}{changed}）",
           "summary-changed": "・書いた後に出典が変わった裏付け {count} 行",
           "no-records": "記録のフォルダがありません: {path}"},
}


def _computer_language() -> str:
    """What this computer is set to, as a name that begins with the language ("ja", "Japanese_Japan", "en_US")."""
    if sys.platform == "win32":
        try:
            import ctypes
            japanese = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x11    # the display language
            return "ja" if japanese else "en"
        except (ImportError, AttributeError, OSError):
            pass
    try:
        return locale.getlocale()[0] or ""
    except ValueError:
        return ""


def computer_lang(environ=None) -> str:
    """The language to answer in while there are no records to say it: the one this computer is set to.

    The variables that set the language of a terminal go first, in their usual order. `C` and `POSIX`
    say nothing about the person. Anything that is not Japanese gives English.
    """
    environ = os.environ if environ is None else environ
    for name in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = environ.get(name) or ""
        if value and value.split(".")[0] not in ("C", "POSIX"):
            break
    else:
        value = _computer_language()
    return "ja" if value.lower().startswith("ja") else "en"


# What the commands that change the records print. key: (English, Japanese)
_SAY = {
    # a command did its work
    "init-done": ("Made the records folder: {path}\n"
                  "Next: run branchrail now, and work through \"What to do\" in its output, in order",
                  "記録のフォルダを作成しました: {path}\n"
                  "次に branchrail now を実行し、出力の「すること」を順に進めてください"),
    "init-no-goal": ("The goal is not written yet. Ask the user for it, "
                     "and write it in 1 sentence under \"# {heading}\" in goal.md",
                     "目的の 1 文が、まだありません。ユーザーに確認して、goal.md の「# {heading}」の下に書いてください"),
    "init-allow": ("Claude Code asks the user before each command that changes the records, and each time the agent "
                   "calls this skill by itself. To stop that, ask the user once, "
                   "then add these to permissions.allow in the user settings (~/.claude/settings.json): {rules}",
                   "Claude Code は、記録を書き換えるコマンドを実行するたびと、AI がこの skill を自分で呼び出すたびに、"
                   "ユーザーに確認を求めます。確認を求めないようにするには、"
                   "ユーザーに 1 回確認してから、ユーザーの設定（~/.claude/settings.json）の permissions.allow に"
                   "次を追加してください: {rules}"),
    "init-linked": ("This folder now uses the records in {path}",
                    "このフォルダは、{path} の記録を使います"),
    "start-done": ("Started session {id} (worktree: {worktree}, branch: {branch})",
                   "セッション {id} を開始しました（ワークツリー {worktree}・ブランチ {branch}）"),
    "add-done": ("Added {id} under {parent}: {title}",
                 "{id} を {parent} の下に追加しました: {title}"),
    "set-done": ("{id} is now \"{status}\" (session {session})",
                 "{id} を「{status}」にしました（{session}）"),
    "set-above": ("The items above, {ids}, are now \"{status}\" too",
                  "親の項目 {ids} も「{status}」にしました"),
    "set-next-moved": ("What to do next on {id} was moved to the end of what to do next on {parent}: {text}",
                       "{id} の次にすることを、{parent} の次にすることの後ろに移しました: {text}"),
    "next-moved-text": ("From {id}: {text}",
                        "{id} から: {text}"),
    "after-next-names": ("What to do next on {others} names {id}. If it is out of date, change it: "
                         "branchrail edit {edit} --next \"<what to do next>\"",
                         "{others} の次にすることに {id} が書いてあります。古くなっていれば、次のコマンドを実行して"
                         "変更してください: branchrail edit {edit} --next \"<次にすること>\""),
    "evidence-numbers": ("Note: the numbers of evidence line {number} \"{label}\" ({numbers}) are not in the source "
                         "{source}. Cite a document that has the numbers (to replace the line: `branchrail edit {id} "
                         "--drop-evidence {number} --evidence \"<text for the map>\" <source file> "
                         "\"<text that is in that file>\"`). If they were counted from the source, such as its lines "
                         "or characters, leave the line as it is",
                         "注意: 裏付け {number} の「{label}」の数字（{numbers}）が、出典 {source} にありません。"
                         "数字が書かれた文書を出典にしてください（入れ替えるには: `branchrail edit {id} "
                         "--drop-evidence {number} --evidence \"<図に出す文>\" <出典のファイル> "
                         "\"<そのファイルにある文字列>\"`）。出典の行や字数を数えた数なら、このままでかまいません"),
    "after-children-finished": ("Every item under {id} is now done or dropped. Finish {id} "
                                "(branchrail set {id} done --evidence ...), or change what to do next on it "
                                "(branchrail edit {id} --next ...)",
                                "{id} の下の項目が、すべて完了か中止になりました。{id} を完了にするか"
                                "（branchrail set {id} done --evidence …）、次にすることを変更してください"
                                "（branchrail edit {id} --next …）"),
    "after-children-finished-left": ("Every item under {id} is now done or dropped. A worktree or a branch of an "
                                     "alternative is left, so after the merge and the removal, finish {id} "
                                     "(branchrail set {id} done --evidence ...), or change what to do next on it "
                                     "(branchrail edit {id} --next ...)",
                                     "{id} の下の項目が、すべて完了か中止になりました。案のワークツリーかブランチが"
                                     "残っているので、マージと削除の後に、{id} を完了にするか"
                                     "（branchrail set {id} done --evidence …）、"
                                     "次にすることを変更してください（branchrail edit {id} --next …）"),
    "edit-done": ("Changed {id}: {fields}",
                  "{id} を変更しました: {fields}"),
    "ask-done": ("{id} now waits for a decision (session {session})",
                 "{id} を判断待ちにしました（{session}）"),
    "comparison-made": ("Comparison page: {path}",
                        "比較ページ: {path}"),
    "comparison-hint": ("A question that compares alternatives is put to the user as a comparison page: write "
                        "{path} first (how: references/comparison.md in this skill's folder), then ask",
                        "案を比べる質問は、比較ページにして見せます。先に {path} を書いてから ask を実行してください"
                        "（書き方は、この skill のフォルダの references/comparison.ja.md にあります）"),
    "comparison-hint-asked": ("To show this question as a comparison page, write {path} with its question in the same "
                              "words as this one, then run branchrail build (how: references/comparison.md in this "
                              "skill's folder)",
                              "比較ページにして見せるなら、{path} に、question をこの質問と同じ文にして書き、"
                              "branchrail build を実行してください"
                              "（書き方は、この skill のフォルダの references/comparison.ja.md にあります）"),
    "comparison-other": ("The data of the comparison page, {path}, is for another question: \"{question}\". To show its "
                         "page, ask the same question in the same words. For this question, write the data again",
                         "比較ページのデータ {path} は、別の質問「{question}」のものです。"
                         "そのページを見せるなら、同じ文で質問してください。"
                         "この質問のページにするなら、データを書き直してください"),
    "comparison-mistakes": ("The data of the comparison page, {path}, has mistakes. Correct them, then ask again",
                            "比較ページのデータ {path} にエラーがあります。修正してから、もう一度 ask を実行してください"),
    "decide-done": ("Recorded the decision. {id} is back to \"{status}\" (session {session})",
                    "決定を記録しました。{id} は「{status}」に戻りました（{session}）"),
    "decide-asked-done": ("Recorded the question and the decision. {id} stays \"{status}\" (session {session})",
                          "質問と決定を記録しました。{id} は「{status}」のままです（{session}）"),
    "pick-done": ("Recorded the decision on {id}, which is back to \"{status}\" (session {session}). "
                  "Dropped: {dropped}. Kept: {kept}. Children left as they were: {rest}",
                  "{id} の決定を記録しました。{id} は「{status}」に戻りました（{session}）。"
                  "中止した案: {dropped}。採用した案: {kept}。変更していない子の項目: {rest}"),
    # the goal changes: `goal`, and `goal --sort` after it
    "goal-done-reword": ("Reworded the goal (session {session}). The words before are kept in the history of goal.md",
                         "目的を言い直しました（{session}）。前の文は goal.md の履歴に残しました"),
    "goal-done-condition": ("Changed a condition of the goal (session {session}). The goal before is kept in the "
                            "history of goal.md",
                            "目的の条件を変えました（{session}）。前の目的は goal.md の履歴に残しました"),
    "goal-done-change": ("Changed the goal (session {session}). The goal before is kept in the history of goal.md",
                         "目的を変えました（{session}）。前の目的は goal.md の履歴に残しました"),
    "goal-item-condition": ("Condition changed ({day})", "条件の変更（{day}）"),
    "goal-item-change": ("Goal changed ({day})", "目的の変更（{day}）"),
    "goal-item-next-condition": ("Sort the open branches for the new condition",
                                 "変わった条件に合わせて、開いている枝を振り分ける"),
    "goal-item-next-change": ("Go over what is done when and what is out of scope again for the new goal, and sort the "
                              "open branches", "新しい目的に合わせて、完了の条件とやらないことを見直し、開いている枝を振り分ける"),
    "goal-item-sorted-condition": ("The open branches are sorted. Finish {id}",
                                   "開いている枝の振り分けは済んだ。{id} を完了にする"),
    "goal-item-sorted-change": ("The open branches are sorted. Go over what is done when and what is out of scope "
                                "again for the new goal, and then finish {id}",
                                "開いている枝の振り分けは済んだ。新しい目的に合わせて、完了の条件とやらないことを見直し、"
                                "{id} を完了にする"),
    "goal-decided-condition": ("Change the condition. Why: {why}", "条件を変える。理由: {why}"),
    "goal-decided-change": ("Change the goal. Why: {why}", "目的を変える。理由: {why}"),
    "goal-step-back": ("{id} is \"{status}\" again: the goal is prepared again",
                       "{id} を「{status}」に戻しました。目的の準備をやり直します"),
    "goal-step-stays": ("{step} stays \"{status}\": a change of a condition does not go back to it. When the branches "
                        "are sorted, finish {id} (branchrail set {id} done --evidence ...)",
                        "{step} は「{status}」のままです（条件の変更では、準備に戻しません）。"
                        "枝の振り分けが済んだら、{id} を完了にしてください（branchrail set {id} done --evidence …）"),
    "goal-waiting": ("Branches waiting to be sorted ({count}): {branches}",
                     "振り分け待ちの枝（{count}）: {branches}"),
    "goal-waiting-none": ("No open branch waits to be sorted", "振り分け待ちの枝はありません"),
    "goal-sort-how": ("Next: for each branch, propose to the user to keep it, check it again, hold it or drop it, with "
                      "the reason. When the user has decided: branchrail goal --sort --keep <ID ...> --recheck <ID ...> "
                      "--hold <ID ...> --drop <ID ...> --why \"<the reason>\"",
                      "次: 枝ごとに、続ける・確かめ直す・保留・中止の案を、理由を付けてユーザーに出してください。"
                      "決まったら、次のコマンドを実行してください: branchrail goal --sort --keep <ID …> "
                      "--recheck <ID …> --hold <ID …> --drop <ID …> --why \"<理由>\""),
    "goal-told": ("{count} sessions in progress started before this change: {ids}. The first line of the next command "
                  "each of them runs tells it",
                  "目的を変える前に始まった進行中のセッション {count} 個（{ids}）には、"
                  "次に実行するコマンドの出力の先頭で知らせます"),
    "goal-earlier": ("Branches held or dropped by earlier changes of the goal ({count}): {items}. To take one up again "
                     "for this goal: branchrail set <ID> doing",
                     "前の目的の変更で保留・中止にした枝（{count}）: {items}。この目的で続ける枝は、"
                     "branchrail set <ID> doing で戻せます"),
    "goal-earlier-item": ("{id} {title} ({status}, {day})", "{id} {title}（{day} に{status}）"),
    "sort-reason-condition": ("Condition changed [[{id}]]: {why}", "条件の変更 [[{id}]]: {why}"),
    "sort-reason-change": ("Goal changed [[{id}]]: {why}", "目的の変更 [[{id}]]: {why}"),
    "sort-recheck-condition": ("Condition changed [[{id}]]: check it again against the new condition. {why}",
                               "条件の変更 [[{id}]]: 新しい条件に照らして確かめ直す。{why}"),
    "sort-recheck-change": ("Goal changed [[{id}]]: check it again against the new goal. {why}",
                            "目的の変更 [[{id}]]: 新しい目的に照らして確かめ直す。{why}"),
    "sort-done": ("Sorted the branches (session {session}): keep {keep} / check again {recheck} / hold {hold} / "
                  "drop {drop}",
                  "枝を振り分けました（{session}）: 続ける {keep}／確かめ直す {recheck}／保留 {hold}／中止 {drop}"),
    "sort-dropped-below": ("The {count} items below {id} that were not finished ({ids}) are dropped too",
                           "{id} の下の終わっていない項目 {count} 個（{ids}）も中止にしました"),
    "sort-sessions": ("Sessions are in progress in the dropped branches: {sessions}. Close them, or move them to "
                      "another branch",
                      "中止にした枝で、セッションが進行中です: {sessions}。閉じるか、ほかの枝に移してください"),
    "sort-session": ("{id} (worktree {worktree})", "{id}（ワークツリー {worktree}）"),
    "sort-left": ("Branches still waiting to be sorted ({count}): {branches}",
                  "まだ振り分けていない枝（{count}）: {branches}"),
    "sort-all": ("Every open branch is sorted. When the decision is done with, finish {id} "
                 "(branchrail set {id} done --evidence ...)",
                 "開いている枝を、すべて振り分けました。決定の作業が済んだら、{id} を完了にしてください"
                 "（branchrail set {id} done --evidence …）"),
    "sort-keep": ("keep", "続ける"),
    "sort-recheck": ("check again", "確かめ直す"),
    "sort-hold": ("held", "保留"),
    "sort-drop": ("dropped", "中止"),
    "sort-wait": ("waiting to be sorted", "振り分け待ち"),
    "close-done": ("Closed session {id} ({how})",
                   "セッション {id} を閉じました（{how}）"),
    # the limit is not named: a number that is named is written up to, and a little over it is a rewrite
    "close-long": ("The handover has {chars} characters. It was written as it is. Aim for {target}",
                   "引き継ぎが {chars} 字あります。そのまま書きました。目安は {target} 字です"),
    "close-left": ("Files not committed in the worktree {worktree}: {count} ({names}). As they are, "
                   "git worktree remove stops when the worktrees are removed. Commit the changes of the "
                   "alternative, move the sources of artifacts that git does not track into the artifacts folder, "
                   "and delete the files that can be made again",
                   "ワークツリー {worktree} に、コミットしていないファイルが {count} 個あります（{names}）。"
                   "このままでは、ワークツリーを削除する git worktree remove がエラーで終了します。"
                   "案の変更はコミットし、git が追跡しない成果物の元のファイルは、成果物のフォルダへ移し、"
                   "作り直せるファイルは削除してください"),
    "close-left-more": ("{count} more", "ほか {count} 個"),
    "close-places": ("{count} worktrees made during this session, where no session ran, are still there "
                     "({names}). From now on the check shows them as worktrees not in the records. Remove "
                     "those whose changes are merged and those not needed: git worktree remove <its folder>",
                     "このセッションの間に作ったワークツリーのうち、どのセッションも作業していないものが {count} 個"
                     "残っています（{names}）。この後の検査は、これらを「記録にないワークツリー」として表示します。"
                     "変更をマージしたものと不要なものは、次のコマンドを実行して削除してください: "
                     "git worktree remove <ワークツリーのフォルダ>"),
    "close-next-alternative": ("What to do next on the alternative {id} is now the same as the handover",
                               "案 {id} の次にすることも、引き継ぎの次にすることにしました"),
    "close-next-replaced": ("What to do next on the alternative {id} was written by another session, and it was "
                            "replaced with the handover",
                            "案 {id} の次にすることは、ほかのセッションが書いた文だったので、"
                            "引き継ぎの次にすることで置き換えました"),
    "close-next-kept": ("What to do next on the alternative {id} was written already, and it was kept. To make it "
                        "the handover: branchrail edit {id} --next \"<what to do next>\"",
                        "案 {id} の次にすることは、書いてあったので、そのままにしました。引き継ぎの文にするには、"
                        "次のコマンドを実行してください: branchrail edit {id} --next \"<次にすること>\""),
    "close-next-check": ("Items this session updated that are not finished: {ids}. If what to do next on one is "
                         "out of date, change it: branchrail edit <ID> --next \"<what to do next>\"",
                         "このセッションが更新した、終わっていない項目: {ids}。古くなった「次にすること」は、"
                         "次のコマンドを実行して変更してください: branchrail edit <ID> --next \"<次にすること>\""),
    "unknown-command": ("To look for an item, run branchrail now <branch ID>. To read 1 item, run branchrail show <ID>",
                        "項目を探すときは branchrail now <枝の ID>、1 つの項目を読むときは branchrail show <ID> を"
                        "実行してください"),
    "closed-done": ("done", "完了"),
    "closed-cut": ("cut short", "中断"),
    "nothing": ("none", "なし"),
    "backup-made": ("Made a backup of the records", "記録のバックアップを作成しました"),
    "backup-same": ("The backup is already up to date", "バックアップは、現在の記録と同じです"),
    "backup-none": ("No backup was made: the records folder is not in a git repository",
                    "バックアップは作成していません: 記録のフォルダが、git のリポジトリの中にありません"),
    "backup-failed": ("The backup could not be made: git failed. The records themselves are written. "
                      "Try: branchrail backup",
                      "バックアップを作成できませんでした（git が失敗しました）。記録そのものは書いてあります。"
                      "もう一度作成するには、次のコマンドを実行してください: branchrail backup"),
    "sources-failed": ("The copy of the sources of the evidence could not be kept: git failed. The records "
                       "themselves are written. When a source is rewritten, its evidence lines are errors",
                       "裏付けの出典の写しを取れませんでした（git が失敗しました）。記録そのものは書いてあります。"
                       "出典を書き換えると、その裏付けの行はエラーになります"),
    "restore-done": ("Brought back {brought} files from the backup. Already the same: {same}. "
                     "Different from the backup, left as they are: {different}",
                     "バックアップから {brought} 個のファイルを戻しました。バックアップと同じだったファイル: {same} 個。"
                     "バックアップと内容が違うので、そのままにしたファイル: {different}"),
    "new-findings": ("After this write, the check reports:", "この書き込みの後に、検査が表示した指摘:"),
    # a command stopped: nothing was written
    "stopped": ("Stopped. {reason}", "中断しました。{reason}"),
    "no-records-init": ("No records here. Ask the user where to keep the records, and for the goal of the project "
                        "in 1 sentence. Then make them: "
                        "branchrail init --lang <ja or en> --goal \"<the goal in 1 sentence>\"",
                        "記録がありません。記録を置くフォルダと、プロジェクトの目的の 1 文を、ユーザーに確認してから、"
                        "次のコマンドを実行して作成してください: "
                        "branchrail init --lang <ja か en> --goal \"<目的の 1 文>\""),
    "records-above": ("There are other records outside this repository: {records}. Ask the user also whether to use "
                      "them. To use them, run: branchrail init --records \"{path}\"",
                      "このリポジトリの外に、別の記録があります: {records}。その記録を使うかどうかも、ユーザーに"
                      "確認してください。使うときは、次のコマンドを実行してください: "
                      "branchrail init --records \"{path}\""),
    "busy": ("Another command has held the lock for more than {seconds} seconds ({path}). "
             "Wait until it ends, and run this command again",
             "ほかのコマンドが、{seconds} 秒より長くロックを保持しています（{path}）。"
             "そのコマンドが終わるのを待って、もう一度実行してください"),
    "busy-mark": ("Another command has held the lock for more than {seconds} seconds ({path}). "
                  "If no command is running, delete that file",
                  "ほかのコマンドが、{seconds} 秒より長くロックを保持しています（{path}）。"
                  "実行中のコマンドがなければ、このファイルを削除してください"),
    "not-writable": ("The records folder cannot be written ({path}: {error}). See whether you may write in it. To read "
                     "the records only, run now, show or check with --read-only",
                     "記録のフォルダに書けません（{path}: {error}）。書く権限を確かめてください。"
                     "記録を読むだけなら、now・show・check に --read-only を付けて実行してください"),
    "write-none": ("The records could not be written ({error}). Nothing was changed",
                   "記録を書けませんでした（{error}）。何も変更していません"),
    "write-partly": ("Writing the records stopped partway ({error}). Written: {written}. Not written: {left}. "
                     "The next branchrail command writes the rest",
                     "記録を書く途中で中断しました（{error}）。書いたファイル: {written}。書けなかったファイル: {left}。"
                     "残りは、次の branchrail のコマンドが書きます"),
    "pending-finished": ("Wrote the rest of a command that had stopped partway ({count} files)",
                         "中断したコマンドの残りを書きました（{count} ファイル）"),
    "pending-edited": ("Not written, because they were changed after that command stopped: {files}. "
                       "What was to be written is in {kept}",
                       "中断した後に内容が変わっていたので、書きませんでした: {files}。書くはずだった内容は {kept} にあります"),
    "read-only-pending": ("A command that had stopped partway left {count} files to write ({files}). In the read-only "
                          "mode they were not written: what is shown is the records with them written",
                          "中断したコマンドの残りが {count} ファイルあります（{files}）。読むだけのモードなので書いていません。"
                          "表示は、残りを書いた後の記録です"),
    "pending-busy": ("A command that had stopped partway left {count} files to write ({files}). Another command is "
                     "writing the records, so they were not written: what is shown is the records with them written. "
                     "The next command that writes the records writes them",
                     "中断したコマンドの残りが {count} ファイルあります（{files}）。ほかのコマンドが記録を書いているので、"
                     "書いていません。表示は、残りを書いた後の記録です。残りは、次に記録を書くコマンドが書きます"),
    "pending-not-writable": ("A command that had stopped partway left {count} files to write ({files}). The records "
                             "folder cannot be written, so they were not written: what is shown is the records with "
                             "them written",
                             "中断したコマンドの残りが {count} ファイルあります（{files}）。記録のフォルダに書けないので、"
                             "書いていません。表示は、残りを書いた後の記録です"),
    "read-only-pending-edited": ("Not taken in, because they were changed after that command stopped: {files}",
                                 "中断した後に内容が変わっていたので、表示に入れていないファイル: {files}"),
    "read-only-stop": ("Read-only mode (the environment variable BRANCHRAIL_READ_ONLY): the records are not written. "
                       "If they need to be written, tell the user so",
                       "読むだけのモード（環境変数 BRANCHRAIL_READ_ONLY）なので、記録を書きません。"
                       "記録を書く必要があるときは、そのことをユーザーに伝えてください"),
    "pending-not-finished": ("The rest of a command that had stopped partway could not be written ({error}). "
                             "Not written: {left}. See whether another program holds them open and whether the disk "
                             "has room, and run this command again",
                             "中断したコマンドの残りを書けませんでした（{error}）。書けなかったファイル: {left}。"
                             "ほかのプログラムが開いたままにしていないかと、ディスクの空きを確認してから、"
                             "もう一度実行してください"),
    "now-pending-not-finished": ("The rest of a command that had stopped partway could not be written ({error}). "
                                 "Not written: {left}. See whether another program holds them open and whether the "
                                 "disk has room, and run branchrail now again. Until then, the commands that change "
                                 "the records stop",
                                 "中断したコマンドの残りを書けませんでした（{error}）。書けなかったファイル: "
                                 "{left}。ほかのプログラムが開いたままにしていないかと、ディスクの空きを確認してから、"
                                 "もう一度 branchrail now を実行してください。それまでは、記録を書き換えるコマンドは"
                                 "エラーで終了します"),
    "would-break":("This write would add an error to the records:",
                    "この書き込みで、記録にエラーが増えます:"),
    "item-missing": ("There is no item {id}", "項目 {id} がありません"),
    "record-missing": ("There is no item or session {id}", "項目にもセッションにも、{id} がありません"),
    "record-unreadable": ("{path} cannot be read. Run: branchrail check",
                          "{path} を読み込めません。検査を実行してください: branchrail check"),
    "files-unreadable": ("Record files cannot be opened: {files}. See whether another program holds them open, "
                         "close it, and run this command again",
                         "開けない記録のファイルがあります: {files}。ほかのプログラムが開いたままにしていないかを"
                         "確認し、閉じてから、もう一度実行してください"),
    "files-not-utf8": ("Record files are not UTF-8: {files}. Save them again as UTF-8, and run this command again",
                       "UTF-8 でない記録のファイルがあります: {files}。UTF-8 で保存し直してから、"
                       "もう一度実行してください"),
    "pointer-unreadable": ("{path} cannot be opened, so where the records are is not known. See whether another "
                           "program holds it open, close it, and run this command again",
                           "{path} を開けないので、記録のフォルダのパスが分かりません。ほかのプログラムが"
                           "開いたままにしていないかを確認し、閉じてから、もう一度実行してください"),
    "id-used": ("The ID {id} is already used ({path})", "ID {id} は、すでに使われています（{path}）"),
    "id-chars": ("The ID {id} cannot be used (letters, digits and hyphens only)",
                 "ID {id} は使えません（使えるのは、文字・数字・ハイフンです）"),
    "id-reserved": ("The ID {id} cannot be used: Windows cannot have a file with that name",
                    "ID {id} は使えません。Windows では、この名前のファイルを作れません"),
    "title-empty": ("Write a title", "名前を書いてください"),
    "status-unknown": ("The status {status} cannot be used. The statuses are: {statuses}",
                       "状態 {status} は使えません。使える状態: {statuses}"),
    "status-ask": ("To ask the user, write the question and your recommendation: "
                   "branchrail ask {id} \"<question>\" \"<recommendation and reason>\"",
                   "ユーザーに質問するときは、質問と推奨を付けて、次のコマンドを実行してください: "
                   "branchrail ask {id} \"<質問>\" \"<推奨と理由>\""),
    "waiting": ("{id} waits for a decision. Write what the user decided: "
                "branchrail decide {id} \"<what was decided>\"",
                "{id} は判断待ちです。ユーザーが決めた内容を書くには、次のコマンドを実行してください: "
                "branchrail decide {id} \"<決めたこと>\""),
    "why-needed": ("\"{status}\" needs a reason: --why \"<reason>\"",
                   "「{status}」には理由が必要です: --why \"<理由>\""),
    "ask-waiting": ("{id} already waits for a decision. Record that decision first: "
                    "branchrail decide {id} \"<what was decided>\"",
                    "{id} は、すでに判断待ちです。先に、次のコマンドを実行して決定を書いてください: "
                    "branchrail decide {id} \"<決めたこと>\""),
    "ask-finished": ("{id} is \"{status}\". Add a new item for the question, or take the item up again first: "
                     "branchrail set {id} doing",
                     "{id} は「{status}」です。質問のための項目を追加するか、先に次のコマンドを実行して"
                     "進行中に戻してください: branchrail set {id} doing"),
    "ask-on-done": ("{id} is \"{status}\". Ask the question in the conversation, and when the user has decided, write the "
                 "question with the decision: branchrail decide {id} \"<what was decided>\" --asked \"<question>\" "
                 "\"<recommendation and reason>\". The item stays \"{status}\". To work on it again, take it up first: "
                 "branchrail set {id} doing",
                 "{id} は「{status}」です。質問は会話の中で行い、ユーザーが決めたら、次のコマンドを実行して"
                 "質問と一緒に書いてください: "
                 "branchrail decide {id} \"<決めたこと>\" --asked \"<質問>\" \"<推奨と理由>\"。"
                 "項目は「{status}」のままです。"
                 "やり直すときは、先に次のコマンドを実行して進行中に戻してください: branchrail set {id} doing"),
    "ask-empty": ("Write both the question and your recommendation with its reason",
                  "質問と、推奨と理由の、両方を書いてください"),
    "not-waiting": ("{id} does not wait for a decision. If the user has decided already, write the question with it: "
                    "branchrail {command} {id} ... --asked \"<question>\" \"<recommendation and reason>\". "
                    "If not, ask first: branchrail ask {id} \"<question>\" \"<recommendation and reason>\"",
                    "{id} は判断待ちではありません。ユーザーがすでに決めたなら、次のコマンドを実行して"
                    "質問と一緒に書いてください: "
                    "branchrail {command} {id} … --asked \"<質問>\" \"<推奨と理由>\"。"
                    "まだなら、先に次のコマンドを実行して質問してください: "
                    "branchrail ask {id} \"<質問>\" \"<推奨と理由>\""),
    "asked-waiting": ("{id} waits for a decision already: its question is in the records. "
                      "Write the decision without --asked: branchrail {command} {id} ...",
                      "{id} は、すでに判断待ちです（質問は記録にあります）。--asked を外して、"
                      "次のコマンドを実行してください: branchrail {command} {id} …"),
    "decision-empty": ("Write what was decided", "決めたことを書いてください"),
    "pick-not-marked": ("{id} is not marked `pick: one`. Mark it first: branchrail edit {id} --pick",
                        "{id} に `pick: one` がありません。先に、次のコマンドを実行して書いてください: "
                        "branchrail edit {id} --pick"),
    "pick-not-child": ("{child} is not directly under {id}. Directly under {id}: {children}",
                       "{child} は、{id} の直下にありません。{id} の直下の項目: {children}"),
    "pick-both": ("{child} is in both --keep and --drop", "{child} が、--keep と --drop の両方にあります"),
    "pick-finished": ("{child} is already \"{status}\"", "{child} は、すでに「{status}」です"),
    "goal-new-empty": ("Write the new goal in 1 sentence", "新しい目的を 1 文で書いてください"),
    "goal-size": ("Write how much the goal changes: --size reword (the same goal in other words), condition (a "
                  "condition of the goal changes) or change (another goal). Ask the user; when in doubt, the larger",
                  "目的の変わり方を書いてください: --size reword（言い直し）、condition（条件の変更）、"
                  "change（目的の変更）。ユーザーに選んでもらい、迷うときは大きいほうにしてください"),
    "goal-why": ("Write the reason: --why \"<the reason>\"", "理由を書いてください: --why \"<理由>\""),
    "goal-no-file": ("{path} is not there. Make the records with branchrail init",
                     "{path} がありません。branchrail init で記録を作成してください"),
    "goal-same": ("The new goal is the same as the goal now", "新しい目的が、いまの目的と同じです"),
    "goal-asked": ("A change of size {size} is a decision of the user. Write the question and the recommendation: "
                   "--asked \"<question>\" \"<recommendation and reason>\"",
                   "{size} の変更は、ユーザーの決定です。質問と推奨を書いてください: "
                   "--asked \"<質問>\" \"<推奨と理由>\""),
    "goal-asked-reword": ("A rewording writes no decision: leave out --asked",
                          "言い直しは決定の項目を作らないので、--asked は付けないでください"),
    "goal-no-step": ("The records have no step to write the decision under", "決定を書くステップが、記録にありません"),
    "goal-sort-options": ("--keep, --recheck, --hold and --drop are for sorting the branches: add --sort",
                          "--keep・--recheck・--hold・--drop は、枝を振り分けるときに使います。--sort を付けてください"),
    "sort-goal-options": ("--sort takes no new goal, --size, --from or --asked. To change the goal, run goal without "
                          "--sort", "--sort には、新しい目的・--size・--from・--asked を付けません。目的を変えるときは、"
                          "--sort を付けずに goal を実行してください"),
    "sort-no-change": ("No change of a condition or of the goal is in the history of goal.md: there is nothing to sort",
                       "goal.md の履歴に、条件か目的の変更がありません。振り分ける枝はありません"),
    "sort-no-item": ("The last change of the goal names no item of the decision in goal.md",
                     "goal.md の最後の目的の変更に、決定を書いた項目がありません"),
    "sort-nothing": ("Name the branches: --keep, --recheck, --hold or --drop <ID ...>",
                     "振り分ける枝を書いてください: --keep・--recheck・--hold・--drop <ID …>"),
    "sort-twice": ("{id} is named twice. Sort each branch once", "{id} が 2 回あります。枝は 1 回ずつ振り分けてください"),
    "sort-not-branch": ("{id} is a step or the item of the decision: sort the branches under the steps",
                        "{id} は、ステップか決定の項目です。ステップの下の枝を振り分けてください"),
    "sort-finished": ("{id} is already \"{status}\"", "{id} は、すでに「{status}」です"),
    "session-missing": ("There is no session {id}", "セッション {id} がありません"),
    "session-closed": ("Session {id} is closed. Start a new one: branchrail start <ID> \"<title>\"",
                       "セッション {id} は閉じています。新しいセッションを始めるには、次のコマンドを実行してください: "
                       "branchrail start <ID> \"<名前>\""),
    "session-not-started": ("This conversation has not started a session. Start one: "
                            "branchrail start <ID> \"<title>\". To go on with a session that is in progress, "
                            "add --by <ID> (in progress: {open})",
                            "この会話は、まだセッションを始めていません。始めるには、次のコマンドを実行してください: "
                            "branchrail start <ID> \"<名前>\"。"
                            "進行中のセッションを続けるときは、--by <ID> を付けてください（進行中: {open}）"),
    "session-elsewhere": ("This conversation has not started a session in this worktree ({worktree}). "
                          "It is in session {id} in the worktree {other}. To go on with it, add --by {id}. "
                          "To start one here: branchrail start <ID> \"<title>\"",
                          "この会話は、このワークツリー（{worktree}）では、まだセッションを始めていません。"
                          "ワークツリー {other} で、セッション {id} の中にいます。続けるときは、--by {id} を付けてください。"
                          "ここで始めるには、次のコマンドを実行してください: branchrail start <ID> \"<名前>\""),
    "session-already": ("This conversation is already in session {id}. Close it first: branchrail close --next \"...\"",
                        "この会話は、すでにセッション {id} の中にいます。先に、次のコマンドを実行して閉じてください: "
                        "branchrail close --next \"…\""),
    "session-none-here": ("No session is in progress in this worktree ({worktree}). Start one: "
                          "branchrail start <ID> \"<title>\". To write for a session of another worktree, "
                          "add --by <ID> (in progress: {open})",
                          "このワークツリー（{worktree}）に、進行中のセッションがありません。"
                          "始めるには、次のコマンドを実行してください: branchrail start <ID> \"<名前>\"。"
                          "ほかのワークツリーのセッションとして書くときは、--by <ID> を付けてください（進行中: {open}）"),
    "session-many-here": ("{count} sessions are in progress in this worktree ({ids}). Add --by <ID>",
                          "このワークツリーで進行中のセッションが {count} 個あります（{ids}）。--by <ID> を付けてください"),
    "time-form": ("The time {value} cannot be read. Write it as 2026-11-06T14:30+09:00",
                  "時刻 {value} の形式が正しくありません。2026-11-06T14:30+09:00 の形式で書いてください"),
    "time-before-session": ("The time {time} is before the start of session {session} ({started})",
                            "時刻 {time} が、セッション {session} の開始（{started}）より前です"),
    "time-before-lines": ("Session {session} has a history line at {last}, which is after the time {time}",
                          "セッション {session} が {last} に書いた履歴の行があり、時刻 {time} より後です"),
    "edit-nothing": ("Nothing to change. Give at least one of: {options}",
                     "変更する欄がありません。次のどれかを付けてください: {options}"),
    "edit-session": ("For a session, only --title and --purpose can be changed",
                     "セッションで変更できるのは、--title と --purpose だけです"),
    "drop-evidence-number": ("{id} has no evidence line {number}. The lines are numbered 1 to {count} "
                             "(branchrail show {id})",
                             "{id} に、裏付け {number} の行はありません。行の番号は 1〜{count} です"
                             "（branchrail show {id}）"),
    "drop-evidence-none": ("{id} has no evidence line to drop", "{id} に、消す裏付けの行はありません"),
    "purpose-heading": ("Line 1 of the body cannot begin with #", "本文の 1 行目を、# で始めることはできません"),
    "init-exists": ("The records folder is already there: {path}", "記録のフォルダが、すでにあります: {path}"),
    "pointer-exists": ("branchrail.toml in {path} already says something else. Edit it by hand",
                       "{path} の branchrail.toml に、別の内容がすでに書いてあります。手作業で修正してください"),
    "restore-none": ("There is no backup to bring files back from", "戻すためのバックアップがありません"),
    "restore-choose": ("There are backups of records in {count} places, and no branchrail.toml says which records this "
                       "folder uses. Ask the user which records to bring back, then run that command:",
                       "記録のバックアップが {count} か所にあり、どの記録を使うかを書いた branchrail.toml がありません。"
                       "どの記録を戻すかをユーザーに確認してから、そのコマンドを実行してください:"),
    "restore-choose-line": ("  branchrail restore --records \"{path}\"  (last backup: {time})",
                            "  branchrail restore --records \"{path}\"（最後のバックアップ: {time}）"),
    "history-lost-stop": ("History lines that are in the backup are gone from the records. Nothing is written "
                          "until they are back. Put them back: branchrail restore --lines",
                          "バックアップにある履歴の行が、記録からなくなっています。戻すまで、記録は書きません。"
                          "次のコマンドを実行して戻してください: branchrail restore --lines"),
    "lines-back": ("Put {lines} history lines back ({items})", "履歴の行を {lines} 行戻しました（{items}）"),
    "lines-none": ("No history line is missing", "なくなった履歴の行はありません"),
    "lines-left": ("Could not mend: {names}. Look at these files by hand",
                   "修正できなかったファイル: {names}。手作業で確認してください"),
    # what `build` prints
    "build-done": ("Map: {path}", "図: {path}"),
    "build-page": ("Comparison page of {id}: {path}", "{id} の比較ページ: {path}"),
    "build-page-mistakes": ("The comparison page of {id} was not made: its data has mistakes (branchrail check)",
                            "{id} の比較ページは作成できませんでした。データにエラーがあります。"
                            "検査を実行してください: branchrail check"),
    "build-opened": ("Map: {path} (opened in the browser)", "図: {path}（ブラウザで開きました）"),
    "build-not-opened": ("The browser could not be opened. Open this file: {path}",
                         "ブラウザを開けませんでした。このファイルを開いてください: {path}"),
    "build-failed": ("The map was not made again: {reason}", "図を作り直せませんでした: {reason}"),
    "build-read-only": ("Map: {path} (read-only mode: not made again. Made {time})",
                        "図: {path}（読むだけのモードなので、作り直していません。前に作ったのは {time}）"),
    "build-read-only-none": ("Map: not made yet (read-only mode: not made)",
                             "図: まだありません（読むだけのモードなので、作っていません）"),
    "build-no-template": ("The template of the map is not there: {path}",
                          "図のひな形がありません: {path}"),
    "build-no-slot": ("The template of the map must have exactly 1 place for the data: {path}",
                      "図のひな形には、データを入れる場所が 1 つだけ必要です: {path}"),
    "build-not-written": ("The map could not be written to {path}: {error}",
                          "図を {path} に書けませんでした: {error}"),
    "build-not-writable": ("the records folder cannot be written ({path}: {error})",
                           "記録のフォルダに書けません（{path}: {error}）"),
    "build-busy": ("another command held the lock for more than {seconds} seconds ({path}). "
                   "When it has ended, run branchrail build",
                   "ほかのコマンドが、{seconds} 秒より長くロックを保持していました（{path}）。"
                   "そのコマンドが終わった後に、branchrail build を実行してください"),
    # what `now` and `show` print
    "now-goal":("Goal: {goal}", "目的: {goal}"),
    "now-goal-reword": (" (reworded on {day})", "（{day} に言い直した）"),
    "now-goal-dated": (" (changed on {day})", "（{day} に変えた）"),
    "now-goal-condition": (" (a condition changed on {day}. The goal before and why: branchrail show {id})",
                           "（{day} に条件を変えた。前の目的と理由: branchrail show {id}）"),
    "now-goal-change": (" (changed on {day}. The goal before and why: branchrail show {id})",
                        "（{day} に変えた。前の目的と理由: branchrail show {id}）"),
    "now-waiting": (" [to be sorted]", "［振り分け待ち］"),
    "now-sort": ("Branches of the goal before, waiting to be sorted: {ids}. To sort: branchrail goal --sort "
                 "--keep <ID ...> --recheck <ID ...> --hold <ID ...> --drop <ID ...> --why \"<the reason>\"",
                 "前の目的のときの枝で、振り分け待ち: {ids}。振り分ける: branchrail goal --sort --keep <ID …> "
                 "--recheck <ID …> --hold <ID …> --drop <ID …> --why \"<理由>\""),
    "told-condition": ("A condition of the goal changed on {day} ({id}).", "目的の条件が {day} に変わりました（{id}）。"),
    "told-change": ("The goal changed on {day} ({id}).", "目的が {day} に変わりました（{id}）。"),
    "told-branch": (" This branch {id} is \"{state}\" now.", "この枝 {id} は「{state}」になりました。"),
    "told-ask": (" Ask the user before going on", "続ける前に、ユーザーに確かめてください"),
    "now-no-goal": ("(not written yet. Ask the user, and write it in 1 sentence under the first heading of {path})",
                    "まだ書いていません。ユーザーに確認して、{path} の最初の見出しの下に、1 文で書いてください"),
    "now-goal-unreadable": ("({path} cannot be opened)", "（{path} を開けません）"),
    "now-goal-not-utf8": ("({path} is not UTF-8)", "（{path} が UTF-8 ではありません）"),
    "now-step": ("Current step: {id} {title} - {purpose}", "現在のステップ: {id} {title} — {purpose}"),
    "now-step-no-purpose": ("(its purpose in this project is not written yet. "
                            "Write it: branchrail edit {id} --purpose \"<1 sentence>\")",
                            "このプロジェクトでの目的が、まだ書いてありません。"
                            "次のコマンドを実行して書いてください: branchrail edit {id} --purpose \"<1 文>\""),
    "now-step-other": (" (how to work: branchrail now {id})", "（進め方: branchrail now {id}）"),
    "now-step-rest": ("... (the rest: {doc})", "…（続き: {doc}）"),
    "now-session": ("This conversation is in session {id} {title}",
                    "現在のセッション: {id} {title}（この会話で始めたセッション）"),
    "now-session-here": ("This worktree is in session {id} {title}",
                         "現在のセッション: {id} {title}（このワークツリーで進行中のセッション）"),
    "now-head": ("{title} ({count})", "{title}（{count}）"),
    "now-more": ("and {count} more", "ほか {count} 件"),
    "now-asks": ("Waiting for a decision", "判断待ち"),
    "now-asks-all": ("Waiting for a decision (all branches)", "判断待ち（すべての枝）"),
    "now-sessions": ("Sessions in progress", "進行中のセッション"),
    "now-sessions-others": ("Other sessions in progress", "ほかの進行中のセッション"),
    "now-doing": ("Items in progress", "進行中の項目"),
    "now-handover": ("Handover", "引き継ぎ"),
    "now-handovers": ("Handover (the session that closed last, per branch)",
                      "引き継ぎ（枝ごとに、最後に閉じたセッション）"),
    "now-handovers-alternatives": ("Handover (the session that closed last, per branch and per alternative of a choice)",
                                   "引き継ぎ（枝ごと、および案を比べて選ぶ項目では案ごとに、最後に閉じたセッション）"),
    "now-carried": ("Carried over and not taken up", "未着手のまま持ち越した項目"),
    "now-ready": ("Ready to start", "着手できる項目"),
    "now-branches": ("Unfinished branches", "未完了の枝"),
    "now-question": (" - question: {question} / {recommendation}", " — 質問: {question}／{recommendation}"),
    "now-question-only": (" - question: {question}", " — 質問: {question}"),
    "now-next": (" - next: {next}", " — 次にすること: {next}"),
    "now-artifacts": (" (artifacts: {path})", "（成果物: {path}）"),
    "now-page": (" (comparison page: {path})", "（比較ページ: {path}）"),
    "now-page-mistakes": (" (the data of the comparison page has mistakes: branchrail check)",
                          "（比較ページのデータにエラーがあるため、branchrail check を実行してください）"),
    "now-records": ("Records and artifacts: {path}/ (outside this worktree, {worktree}. Artifacts go into "
                    "artifacts/<item ID>/ in it)",
                    "記録と成果物のパス: {path}/（このワークツリー {worktree} の外）。成果物は、その中の "
                    "artifacts/<項目の ID>/ に置いてください"),
    "now-records-kept": ("Records and artifacts: {path}/ (artifacts go into artifacts/<item ID>/ in it)",
                         "記録と成果物のパス: {path}/（成果物は、その中の artifacts/<項目の ID>/ に置いてください）"),
    "now-session-line": ("{id} {title} (since {day}, worktree {worktree}, branch {branch}{stall})",
                         "{id} {title}（{day} から・ワークツリー {worktree}・ブランチ {branch}{stall}）"),
    "now-stall": (", no update for {days} days", "・更新なし {days} 日"),
    "now-branch": ("Branch {id} {title}{purpose}", "枝 {id} {title}{purpose}"),
    "now-purpose": (" - {purpose}", " — {purpose}"),
    "now-finished": ("Finished items: {done} done, {dropped} dropped", "終わった項目: 完了 {done}・中止 {dropped}"),
    "now-dropped": (" (dropped: {ids}. The reason: branchrail show <ID>)",
                    "（中止した項目 {ids} の理由は、branchrail show <ID> で表示できます）"),
    "now-others": ("Other branches: {count} (sessions in progress: {sessions}). The list: branchrail now",
                   "ほかの枝: {count}（進行中のセッション {sessions}）。一覧は branchrail now で表示できます"),
    "now-row": ("{id} {title}: {counts}", "{id} {title}: {counts}"),
    "now-row-done": ("done {done}/{all}", "完了 {done}/{all}"),
    "now-row-sessions": (" (sessions in progress: {ids})", "（進行中のセッション: {ids}）"),
    "now-count": ("{label} {count}", "{label} {count}"),
    "now-join": (", ", "・"),
    "now-handover-line": ("{id} ({branch}, closed {day})", "{id}（{branch}・{day} に閉じた）"),
    "now-handover-before": ("before it: {id} ({branch}, closed {day})",
                            "1 つ前のセッション: {id}（{branch}・{day} に閉じた）"),
    "now-handover-gap": (" ", ""),
    "now-rest": (" (the rest: branchrail show {id})", "（続き: branchrail show {id}）"),
    "now-label-next": ("next", "次にすること"),
    "now-label-found": ("found", "分かったこと"),
    "now-label-cut": ("cut short", "中断"),
    "now-labelled": ("{label}: {text}", "{label}: {text}"),
    "now-parts": (" / ", "／"),
    "now-doc": (" ({name}: {chars} characters)", "（{name} {chars} 字）"),
    "now-id-state": ("{id} (now: {state})", "{id}（現在は{state}）"),
    "now-check": ("Check: {errors} errors, {warnings} warnings", "検査: エラー {errors}・警告 {warnings}"),
    "now-check-more": (" (see: branchrail check)", "（詳細は branchrail check で表示できます）"),
    "now-kind": ("{level}  {label} {count}: {places}  [{code}]", "{level}  {label} {count}: {places}  [{code}]"),
    "now-places": (", ", ", "),
    "now-ready-more": (" (the list: branchrail now{branch} --ready)", "（一覧: branchrail now{branch} --ready）"),
    "now-lost": ("{count} history lines are gone from the records. Put them back before anything else: "
                 "branchrail restore --lines",
                 "履歴の行が {count} 行、記録からなくなっています。ほかの作業より先に、"
                 "次のコマンドを実行して戻してください: branchrail restore --lines"),
    "now-unreadable": ("Record files cannot be opened: {files}. See whether another program holds them open, "
                       "close it, and run branchrail now again. Until then, the commands that change the records stop",
                       "開けない記録のファイルがあります: {files}。ほかのプログラムが開いたままにしていないかを確認し、"
                       "閉じてから、もう一度 branchrail now を実行してください。"
                       "それまでは、記録を書き換えるコマンドはエラーで終了します"),
    "now-not-utf8": ("Record files are not UTF-8: {files}. Save them again as UTF-8, and run branchrail now again. "
                     "Until then, the commands that change the records stop",
                     "UTF-8 でない記録のファイルがあります: {files}。UTF-8 で保存し直してから、もう一度 branchrail now を"
                     "実行してください。それまでは、記録を書き換えるコマンドはエラーで終了します"),
    "now-start": ("To begin: branchrail start <session ID> \"<title>\" \"<what this session is to finish>\"",
                  "セッションを始めるには、次のコマンドを実行してください: "
                  "branchrail start <セッションの ID> \"<名前>\" \"<このセッションで終えること>\""),
    "now-close": ("To end: branchrail close --next \"<what to do next>\" --found \"<what was found out>\"",
                  "セッションを終えるには、次のコマンドを実行してください: "
                  "branchrail close --next \"<次にすること>\" --found \"<分かったこと>\""),
    "now-choose": ("{count} sessions are in progress in this worktree: {ids}. Ask the user which one this work "
                   "continues, and add --by <session ID> to the commands that change the records",
                   "このワークツリーで進行中のセッションが {count} 個あります: {ids}。どのセッションの続きかを"
                   "ユーザーに確かめ、記録を書き換えるコマンドに --by <セッションの ID> を付けてください"),
    "now-no-branch": ("There is no item {id}. The unfinished branches are shown instead",
                      "項目 {id} がありません。代わりに、未完了の枝を表示します"),
    "now-ready-no-branch": ("There is no item {id}. The items of every branch are shown instead",
                            "項目 {id} がありません。代わりに、すべての枝の項目を表示します"),
    "now-failed": ("Could not work out where the project stands: {error}. Run: branchrail check",
                   "現状を表示できませんでした: {error}。検査を実行してください: branchrail check"),
    "show-head": ("{id} {title} - {status}", "{id} {title} — {status}"),
    "show-purpose": ("Purpose: {purpose}", "目的: {purpose}"),
    "show-above": ("Above: {chain}", "親の項目: {chain}"),
    "show-arrow": (" < ", " ← "),
    "show-after": ("Must be done first: {items}", "先に完了が必要な項目: {items}"),
    "show-after-item": ("{id} ({status})", "{id}（{status}）"),
    "show-no-item": ("not in the records", "記録にない"),
    "show-next": ("Next: {next}", "次にすること: {next}"),
    "show-children": ("Items below", "子の項目"),
    "show-options": ("Alternatives (one is to be chosen)", "案（比べて 1 つを選ぶ）"),
    "show-evidence": ("Evidence", "裏付け"),
    "show-evidence-line": ("{number}. {label} ({source})", "{number}. {label}（{source}）"),
    "show-artifacts": ("Artifacts: {path}", "成果物: {path}"),
    "show-artifacts-none": ("Artifacts: {path} (none yet)", "成果物: {path}（まだありません）"),
    "show-artifacts-folder": ("{folder} (files: {count})", "{folder}（{count} 個）"),
    "show-history": ("History", "履歴"),
    "show-carry": ("carried over", "持ち越し"),
    "show-ask-question": ("question: {text}", "質問: {text}"),
    "show-ask-recommendation": ("recommendation: {text}", "推奨: {text}"),
    "show-bar": (" | ", "｜"),
    "show-session": ("Session {id} {title} - {state}", "セッション {id} {title} — {state}"),
    "show-session-open": ("in progress", "進行中"),
    "show-session-times": ("Started {started}{ended}. Worktree {worktree}, branch {branch}",
                           "開始 {started}{ended}・ワークツリー {worktree}・ブランチ {branch}"),
    "show-session-ended": (", ended {ended}", "・終了 {ended}"),
    "show-updated": ("Items it updated", "更新した項目"),
    "show-goal-condition": ("Condition of the goal changed on {day} (session {session})",
                            "目的の条件の変更（{day}・{session}）"),
    "show-goal-change": ("Goal changed on {day} (session {session})", "目的の変更（{day}・{session}）"),
    "show-goal-before": ("Goal before: {goal}", "前の目的: {goal}"),
    "show-goal-after": ("New goal: {goal}", "新しい目的: {goal}"),
    "show-goal-why": ("Why: {why}", "理由: {why}"),
    "show-goal-from": ("Led to by: {id} {title}", "きっかけ: {id} {title}"),
    "show-goal-sorted": ("Sorted: keep {keep} / check again {recheck} / hold {hold} / drop {drop}",
                         "振り分け: 続ける {keep}／確かめ直す {recheck}／保留 {hold}／中止 {drop}"),
    "show-goal-away": ("Branches held or dropped by this change", "この変更で保留・中止にした枝"),
    "show-goal-under": ("Items below them that went with them ({count}): {ids}",
                        "一緒に中止にした下の項目（{count}）: {ids}"),
    "show-goal-waiting": ("Still waiting to be sorted: {ids}", "まだ振り分けていない枝: {ids}"),
    # the comparison page
    "page-meta": ("Item {id}, {status}, asked on {date}", "記録の項目 {id}・{status}・{date} に質問した"),
    "page-meta-decided": ("Item {id}, asked on {date}", "記録の項目 {id}・{date} に質問した"),
    "page-meta-new": ("Item {id}, not asked yet", "記録の項目 {id}・まだ質問していない"),
    "page-decided": ("Decided ({date})", "決定（{date}）"),
    "page-held-title": ("The comparison page of item {id}", "記録の項目 {id} の比較ページ"),
    "page-held-meta": ("Item {id}", "記録の項目 {id}"),
    "page-held": ("The data of this page has mistakes. The comparison is not shown until they are corrected.",
                  "このページのデータにエラーがあるので、修正するまで比較を表示しません。"),
    "page-held-mistakes": ("Mistakes in the data ({count})", "データのエラー（{count}）"),
    "page-held-fix": ("How to correct them", "修正方法"),
    "page-held-tell": ("Tell the AI: \"Correct the mistakes that branchrail check finds.\" Once they are corrected, "
                       "this page shows the comparison again.",
                       "AI に「branchrail check のエラーを修正してください」と伝えてください。"
                       "修正すると、このページに比較が戻ります。"),
    "page-ask": ("What to decide, and the recommendation", "依頼事項と推奨案"),
    "page-one": (" (choose 1)", "（1 つを選んでください）"),
    "page-some": (" (choose which to put in: they can be combined)", "（組み合わせられる案から、入れる案を決めてください）"),
    "page-recommend": ("Recommended: {text}", "推奨: {text}"),
    "page-changes-if": ("When the recommendation changes", "推奨が変わる条件"),
    "page-term": ("Term", "用語"),
    "page-meaning": ("Meaning", "意味"),
    "page-compare": ("Comparison", "比較表"),
    "page-option": ("Alternative", "案"),
    "page-change": ("Change", "変更点"),
    "page-merit": ("Merits", "メリット"),
    "page-demerit": ("Drawbacks", "デメリット"),
    "page-recommended": ("Recommended", "推奨"),
    "page-rec-one": ("Recommended", "推奨"),
    "page-rec-in": ("Put in (recommended)", "入れる（推奨）"),
    "page-rec-out": ("Leave out", "入れない"),
    "page-dropped": ("Alternatives looked at and left out before the comparison:", "検討して、比べる前に外した案:"),
    "page-what": ("What it is", "内容"),
    "page-why": ("Why it was left out", "外した理由"),
    "page-screens": ("Screens compared", "画面の比較"),
    "page-screens-note": ("The pink lines mark what to compare. Click a picture to open it at full size.",
                          "ピンクの枠は、見比べる部分です。画像をクリックすると、元の大きさで開きます。"),
    "page-screens-play": (" Sounds and videos play on this page.", "音と動画は、このページの中で再生できます。"),
    "page-point": ("What to compare", "比較のポイント"),
    "page-links": ("Prototypes and documents", "試作と資料"),
    "page-values": ("Measured values", "測定値"),
    "page-measured": ("What was measured", "項目"),
    "page-value": ("Value", "値"),
    "page-source": ("Source (the file, and the text in it)", "出典（ファイルと、その中の文字列）"),
    "page-values-note": ("When the page was made, the command checked that each text is in its source file.",
                         "出典の文字列が出典のファイルの中にあることは、ページを作成したときにコマンドで確認しました。"),
    "page-after-all": ("After the decision, and what was not checked", "決定後の作業と、確認していない範囲"),
    "page-after": ("After the decision", "決定後の作業"),
    "page-unchecked": ("Not checked", "確認していない範囲"),
}

SAY = {"en": {key: entry[0] for key, entry in _SAY.items()},
       "ja": {key: entry[1] for key, entry in _SAY.items()}}


def say(key: str, lang: str, **args) -> str:
    return SAY[lang][key].format(**args)


# What the page of the diagram shows. key: (English, Japanese). The page fills in {name}.
_MAP = {
    # the lists above the diagram: the same words as `now`
    "top-ask": _SAY["now-asks"],
    "top-running": _SAY["now-sessions"],
    "top-parallel": (" ({n} in parallel)", "（{n} つが並列）"),
    "top-stalled": ("Sessions without an update", "更新のないセッション"),
    "top-days": (" ({n} days)", "（{n} 日間）"),
    "top-carried": _SAY["now-carried"],
    "top-ready": _SAY["now-ready"],
    "top-decided": ("Recent decisions", "最近の決定"),
    "decided-day": ("Decided on {day} ({n})", "{day} の決定 {n} 件"),
    "top-drift": ("Differences from git", "git とのずれ"),
    "findings": ("Findings", "警告"),
    "level-error": ("Error", "エラー"),
    "level-warning": ("Warning", "警告"),
    # with an error in the records: the count of the findings comes first, under these names
    "top-errors": ("Errors {errors}, warnings {warnings}", "エラー {errors}・警告 {warnings}"),
    "top-errors-name": ("Errors", "エラー"),
    "top-warnings-name": (", warnings", "・警告"),
    # what the user can hand to the AI: under each finding, and when the diagram could not be drawn
    "say-to-ai": ("Words to hand to the AI", "AI に渡す言葉"),
    "fix-error": ("Fix the error of branchrail check in {path}", "branchrail check のエラー（{path}）を修正してください"),
    "fix-warning": ("Look into the warning of branchrail check in {path}",
                    "branchrail check の警告（{path}）を確認してください"),
    "failed-ask": ("The map could not be drawn ({error}). Fix the errors of branchrail check, then make the map "
                   "again with branchrail build", "図を描けませんでした（{error}）。branchrail check のエラーを修正してから、"
                   "branchrail build で図を作り直してください"),
    # the current step, at the start of the row above the diagram
    "step-now": ("Current step", "現在のステップ"),
    "step-now-hint": ("{name}. Click to show the details of this step and how to work in it",
                      "{name}。クリックすると、このステップの詳細と進め方を表示します"),
    # under the diagram of a project that has no item yet
    "empty-guide": ("Tell the AI /branchrail, and the work starts with the step {step}. Click the name of a step to read "
                    "how to work in it", "AI に /branchrail と伝えると、「{step}」のステップから作業が始まります。"
                    "ステップの名前をクリックすると、進め方を表示します"),
    "empty-guide-plain": ("Tell the AI /branchrail, and the work starts", "AI に /branchrail と伝えると、作業が始まります"),
    "decided-days": ("Decisions recorded in the last {n} days, the newest first. Click one to show its item",
                     "この {n} 日間に記録された決定（新しい順）。クリックすると、その項目を表示します"),
    "drift-hint": ("Where the records differ from the worktrees and branches of git",
                   "記録と、git のワークツリー・ブランチが違っている箇所"),
    "list-hint": ("Click a row to show its box on the map", "行をクリックすると、図の中のその箱を表示します"),
    "back-to-ask": ("Back to the items waiting for a decision", "判断待ちの一覧へ戻る"),
    "back-to-list": ("Back to the list", "一覧へ戻る"),
    "nav-prev": ("Previous", "前へ"),
    "nav-next": ("Next", "次へ"),
    "nav-at": ("{n} / {total}", "{n} / {total}"),
    # the field that finds an item or a session: its button, the field, what is said under the candidates, and the names of
    # the texts that a candidate was found in (the other names are those of the details)
    "find": ("Find an item or a session (key /)", "項目とセッションを探す（キー /）"),
    "find-place": ("ID, name or words", "ID・名前・文の一部"),
    "find-hint": ("Finds by the ID, the name, the purpose, what to do next, a question, a recommendation or what was decided. "
                  "↑ ↓ to choose, Enter to open",
                  "ID・名前・目的・次にすること・質問・推奨・決めたことから探します。↑ ↓ で選び、Enter で開きます"),
    "find-none": ("Nothing found", "見つかりません"),
    "find-more": ("{n} of {total}. More letters narrow them", "{total} 件のうち {n} 件。文字を追加すると絞り込めます"),
    "find-question": ("Question", "質問"),
    "find-rec": ("Recommendation", "推奨"),
    "find-decided": ("What was decided", "決めたこと"),
    "ses-started": ("Started {time}", "開始 {time}"),
    "ses-worktree": ("Worktree {name}", "ワークツリー {name}"),
    "ses-branch": ("Branch {name}", "ブランチ {name}"),
    "built": ("Map made: {time}", "図を作成した日時: {time}"),
    "fresh": ("A new map is ready", "新しい図があります"),
    "fresh-hint": ("Click to load the new map", "クリックすると、新しい図に切り替わります"),
    "around-on": ("Arrows go around boxes: on", "矢印の回り道: あり"),
    "around-off": ("Arrows go around boxes: off", "矢印の回り道: なし"),
    "around-hint": ("{state}. Where an arrow comes to the side of a box and another box is on its way, the arrow goes above or "
                    "below that box. Click to turn this on or off",
                    "{state}。矢印が箱の横に入る所にほかの箱があるときは、その箱の上か下を通します。"
                    "クリックすると、あり・なしを切り替えます"),
    "failed": ("The map could not be drawn: {error}", "図を描けませんでした: {error}"),
    # the buttons on the canvas
    "zoom-out": ("Zoom out", "縮小"),
    "zoom-one": ("Back to 100%", "100% に戻す"),
    "zoom-in": ("Zoom in", "拡大"),
    "fit": ("Show all", "全体を表示"),
    "reset": ("Back to the automatic layout", "自動配置に戻す"),
    # the boxes
    "goal": ("Goal", "目的"),
    "goal-hint": ("Click to show how this project is run", "クリックすると、このプロジェクトの方針を表示します"),
    # after the goal changed: in the box of the goal, the marks of the branches of the goal before, and beside goal.md
    "goal-reword": ("Reworded on {day}", "{day} に言い直した"),
    "goal-condition": ("A condition changed on {day} ({id}). The goal before:", "{day} に条件を変えた（{id}）。前の目的:"),
    "goal-change": ("Changed on {day} ({id}). The goal before:", "{day} に目的を変えた（{id}）。前の目的:"),
    "sort-wait": ("Of the goal before: to be sorted", "前の目的のとき・振り分け待ち"),
    "sort-keep": ("Goes on", "続ける"),
    "sort-recheck": ("To be checked again", "確かめ直す"),
    "sort-hold": ("Of the goal before: held", "前の目的のとき・保留"),
    "sort-drop": ("Of the goal before: dropped", "前の目的のとき・中止"),
    "old-branches": ("Branches of the goal before {n}", "前の目的のときの枝 {n}"),
    "old-others": ("{n} more", "ほか {n}"),
    "goal-history": ("Changes of the goal ({n})", "目的の変更（{n}）"),
    "goal-history-reword": ("Reworded on {day}", "{day} の言い直し"),
    "goal-history-condition": ("Condition changed on {day}", "{day} の条件の変更"),
    "goal-history-change": ("Goal changed on {day}", "{day} の目的の変更"),
    "goal-why": ("Why: {why}", "理由: {why}"),
    "goal-under": ("Dropped with them, below them ({n}): {ids}", "一緒に中止にした下の項目（{n}）: {ids}"),
    "next": ("Next: {text}", "次にすること: {text}"),
    "question": ("Question: {text}", "質問: {text}"),
    "no-evidence": ("No evidence", "裏付けなし"),
    "findings-n": ("Findings {n}", "警告 {n}"),
    "artifacts-n": ("Artifacts {n}", "成果物 {n}"),
    "pick-one": ("Choose 1 of these", "案を比べて 1 つを選ぶ"),
    "carried-from": ("Carried over (from {id})", "持ち越し（{id} から）"),
    "carried-times": ("Carried over {n} times in a row", "{n} 回連続で持ち越し"),
    "waits-for": ("Waits for {ids}", "{ids} の完了待ち"),
    "join": (", ", "・"),
    "paren": (" ({text})", "（{text}）"),
    "idle-days": ("No update for {n} days", "{n} 日間更新なし"),
    "ses-open": ("In progress", "進行中"),
    "ses-cut": ("Cut short", "中断"),
    "ses-done": ("Finished", "完了"),
    "ses-carried": (", carried over {n}", "・持ち越し {n} 件"),
    # the frames
    "fold-show": ("Open where it is", "その場で開く"),
    "fold-hide": ("Fold where it is", "その場で折りたたむ"),
    "counts": ("Finished {closed}, left {open}", "完了 {closed}・残り {open}"),
    "counts-dropped": ("Finished {closed}, dropped {dropped}, left {open}", "完了 {closed}・中止 {dropped}・残り {open}"),
    "folded": ("Click to open only this branch", "クリックすると、この枝だけを開きます"),
    "folded-sessions": ("Sessions {n}", "セッション {n} 件"),
    "folded-running": (" ({n} in progress)", "（進行中 {n}）"),
    "folded-branches": ("Branches inside {n}", "中の枝 {n}"),
    "folded-ask": ("Waiting for a decision {n}", "判断待ち {n}"),
    "folded-stalled": ("Sessions without an update {n}", "更新のないセッション {n}"),
    "older-show": ("{n} earlier sessions (click to show)", "これより前のセッション {n} 件（クリックで表示）"),
    "older-hide": ("Fold the {n} older sessions", "古いセッション {n} 件を折りたたむ"),
    "pile-n": ("{label} {n}", "{label} {n}"),
    "pile-show": ("{label} (click to show)", "{label}（クリックで表示）"),
    "pile-hide": ("{label} (click to fold)", "{label}（クリックで折りたたむ）"),
    "rest-n": ("{n} more items", "ほか {n} 件の項目"),
    "more-branches": ("{n} more branches", "ほか {n} 本の枝"),
    "more-hint": ("Click to list them", "クリックすると、一覧を表示します"),
    # what is related to the box that is chosen
    "rel-carried-by": ("Session that carried it over", "持ち越したセッション"),
    "rel-updated-by": ("Session that updated it", "更新したセッション"),
    "rel-first": ("Must be done first", "先に完了が必要"),
    "rel-waits": ("Waits for this", "この項目の完了を待っている"),
    "rel-session": ("Session of this branch", "この枝のセッション"),
    "rel-updated": ("Updated item", "更新した項目"),
    "rel-inside": ("In here", "この中"),
    # the details of a box, in the panel on the right: the name of the panel, and what is in it
    "detail-item": ("Details of the item", "項目の詳細"),
    "detail-session": ("Details of the session", "セッションの詳細"),
    "detail-step": ("Details of the step", "ステップの詳細"),
    "detail-branch": ("Details of the branch", "枝の詳細"),
    "kind-step": ("step", "ステップ"),
    "kind-branch": ("branch", "枝"),
    "pop-next": ("What to do next", "次にすること"),
    "pop-purpose": ("Purpose", "目的"),
    "pop-reason": ("Reason", "理由"),
    "pop-evidence": ("Evidence", "裏付け"),
    "source": ("Source: {source} \"{text}\"", "出典: {source}「{text}」"),
    "evidence-none": ("None (only said to be done)", "なし（完了の申告のみ）"),
    "pop-page": ("Comparison page", "比較ページ"),
    "page-open": ("Open the comparison page", "比較ページを開く"),
    "pop-artifacts": ("Artifacts", "成果物"),
    "pop-history": ("History", "履歴"),
    "pop-command": ("Command to hand to the AI", "AI に渡すコマンド"),
    "copy": ("Copy", "コピー"),
    "copied": ("Copied", "コピーしました"),
    "pop-decided": ("what was decided", "決めたこと"),
    "pop-cut": ("Why it was cut short", "中断の理由"),
    "pop-found": ("What was found", "分かったこと"),
    "pop-handover": ("Handover", "引き継ぎ"),
    "pop-updated": ("Items it updated", "更新した項目"),
    "pop-carried": ("Items it carried over", "持ち越した項目"),
    "pop-parallel": ("Sessions of the same period", "同じ時期のセッション"),
    "range": ("{from} to {to}", "{from}〜{to}"),
    "pop-keep": ("<ID to keep>", "<採用する案の ID>"),
    "pop-drop": ("<ID to drop>", "<採用しない案の ID>"),
    "compare-title": ("Compare the alternatives", "案を比べる"),
    "compare-none": ("No artifact yet", "成果物はまだありません"),
    "compare-missing": ("Not in this alternative", "この案にはありません"),
    "compare-nth": ("Picture {n}", "{n} 枚目"),
    "compare-others": ("Other files", "ほかのファイル"),
    "compare-long": ("{n} characters. Longer than {limit}, so only its name is here",
                     "{n} 字。{limit} 字を超えるので、ここでは名前だけを表示します"),
    "compare-long-big": ("Longer than {limit} characters, so only its name is here",
                         "{limit} 字を超えるので、ここでは名前だけを表示します"),
    "compare-over": ("{n} characters. The md files of this alternative are longer than {limit} characters together, so only its name is here",
                     "{n} 字。この案の md の合計が {limit} 字を超えるので、ここでは名前だけを表示します"),
    "compare-whole": ("Show all", "すべてを表示"),
    "compare-short": ("Show less", "短くする"),
    "compare-open": ("Compare the {n} alternatives side by side", "{n} つの案を並べて比べる"),
    "flip-open": ("Switch between them", "重ねて見比べる"),
    "flip-title": ("Switch between the alternatives", "案を重ねて見比べる"),
    "flip-keys": ("← → alternative · ↑ ↓ row · Esc close", "← → 案を切り替える・↑ ↓ 前後の行・Esc 閉じる"),
    "guide-title": ("How to work in this step", "このステップの進め方"),
    "docs-title": ("How this project is run", "このプロジェクトの方針"),
    "close": ("Close", "閉じる"),
    # the checks of what is on the screen
    "stat-over": ("Arrows over a box", "箱に重なる矢印"),
    "stat-overlap": ("Boxes that overlap", "重なった箱"),
    "stat-frame-overlap": ("Frames that overlap", "重なった枠"),
    "stat-cut": ("Texts cut short", "途中で切れた文字"),
    "stat-external": ("Loaded from outside", "外部からの読み込み"),
    "stat-hint": ("Click to mark the places in red", "クリックすると、該当の箇所を赤で示します"),
    # the legend: the name of its button, the names of its 3 parts, and its rows
    "legend": ("Legend", "凡例"),
    "legend-status": ("Statuses", "状態"),
    "legend-arrows": ("Arrows", "矢印"),
    "legend-around": ("Dotted line", "点線の囲み"),
    "legend-around-text": ("Branches or items that go on in the next line", "折り返して並べた枝や項目のまとまり"),
    "legend-no-evidence": ("Done (no evidence)", "完了（裏付けなし）"),
    "legend-seq": ("Order of steps and sessions, forks and joins", "ステップとセッションの順番・枝分かれ・合流"),
    "legend-work": ("Items being worked on now", "現在取り組んでいる項目"),
    "legend-carry": ("Items carried over", "持ち越した項目"),
    "legend-dep": ("Items that must be done first", "先に完了が必要な項目"),
}

MAP = {"en": {key: entry[0] for key, entry in _MAP.items()},
       "ja": {key: entry[1] for key, entry in _MAP.items()}}


# code: (level, English, Japanese)
_FINDINGS = {
    "config-syntax": ("error", "Cannot read `{file}`: {detail}",
                      "`{file}` を読み込めません: {detail}"),
    "config-value": ("error", "`{field}` in `{file}` has a value that cannot be used",
                     "`{file}` の `{field}` の値は使えません"),
    "config-place": ("error",
                     "`{field}` is written in `branchrail.toml`, which holds only `records`. "
                     "Move it to `config.toml` in the records folder",
                     "`branchrail.toml` に `{field}` があります。`branchrail.toml` に書けるのは `records` だけです。"
                     "記録のフォルダの `config.toml` に移してください"),
    "frontmatter-missing": ("error", "The fields at the top are not enclosed in `---` lines",
                            "先頭の欄が `---` で囲まれていません"),
    "frontmatter-line": ("error", "A line in the top fields is not `name: value`: {line}",
                         "先頭の欄に、`名前: 値` の形でない行があります: {line}"),
    "field-duplicate": ("error", "The `{field}` field appears twice",
                        "`{field}` の欄が 2 つあります"),
    "field-required": ("error", "The required field `{field}` is missing",
                       "必須の欄 `{field}` がありません"),
    "id-filename": ("error", "The ID ({id}) differs from the file name",
                    "ID（{id}）が、ファイルの名前と違います"),
    "id-duplicate": ("error", "The same ID ({id}) is also in {other}",
                     "同じ ID（{id}）が {other} にもあります"),
    "id-chars": ("error",
                 "The ID ({id}) cannot be used (letters, digits and hyphens only, with at least 1 letter or digit)",
                 "ID（{id}）は使えません。使えるのは文字・数字・ハイフンで、文字か数字を 1 つ以上入れてください"),
    "parent-missing": ("error", "The item [[{target}]] written in `parent` does not exist",
                       "`parent` に書いた項目 [[{target}]] がありません"),
    "parent-many": ("error", "`parent` names more than 1 item ({parents}). An item has 1 parent",
                    "`parent` に、項目が 2 つ以上書いてあります（{parents}）。親は 1 つにしてください"),
    "parent-cycle": ("error", "Following `parent` leads back to this item",
                     "`parent` をたどると、この項目に戻ります"),
    "after-missing": ("error", "The item [[{target}]] written in `after` does not exist",
                      "`after` に書いた項目 [[{target}]] がありません"),
    "after-cycle": ("error", "Following `after` leads back to this item",
                    "`after` をたどると、この項目に戻ります"),
    "after-waits-above": ("warning",
                          "This item waits for [[{target}]], and further on [[{holder}]] waits for [[{above}]], "
                          "which is above this item. [[{above}]] is not done before this item is, so neither can "
                          "start. Make [[{holder}]] wait for an item inside [[{above}]] that is finished first "
                          "(`branchrail edit {holder} --after <ID>`)",
                          "この項目は [[{target}]] を待ち、その先で [[{holder}]] が、この項目の上の [[{above}]] を待っています。"
                          "[[{above}]] はこの項目が終わるまで完了しないので、どちらも着手できません。"
                          "[[{holder}]] が待つ項目を、[[{above}]] の中の先に終える項目に替えてください"
                          "（`branchrail edit {holder} --after <ID>`）"),
    "status-unknown": ("error", "The status value `{status}` cannot be used",
                       "状態の値 `{status}` は使えません"),
    "pick-value": ("error", "`pick: {value}` cannot be used (`one`)",
                   "`pick: {value}` は使えません（`one`）"),
    "step-missing": ("error", "`parent` is empty but there is no `step` (an item directly under the goal is a step)",
                     "`parent` が空なのに、`step` がありません（目的の直下の項目は、ステップにします）"),
    "step-misplaced": ("error", "`step` is written although `parent` is written",
                       "`parent` があるのに、`step` があります"),
    "step-unknown": ("error", "No step md matches `step: {step}`",
                     "`step: {step}` に合うステップの md がありません"),
    "step-purpose-empty": ("error", "The purpose of the step (line 1 of the body) is empty",
                           "ステップの目的（本文の 1 行目）が空です"),
    "file-unreadable": ("error", "Cannot open the record file (another program may hold it open)",
                        "記録のファイルを開けません（ほかのプログラムが開いたままにしていないかを確認してください）"),
    "file-not-utf8": ("error", "The record file is not UTF-8 (save it again as UTF-8)",
                      "記録のファイルが UTF-8 ではありません（UTF-8 で保存し直してください）"),
    "step-doc-unreadable": ("error", "Cannot open the step md (another program may hold it open)",
                            "ステップの md を開けません（ほかのプログラムが開いたままにしていないかを確認してください）"),
    "history-line": ("error", "Cannot read the time or the word of a history line: {line}",
                     "履歴の行の、時刻か語の形式が正しくありません: {line}"),
    "history-session": ("error", "The session {session} written in the history does not exist",
                        "履歴に書いたセッション {session} がありません"),
    "history-order": ("error", "A history line has an earlier time than the line before it: {line}",
                      "履歴の行が、前の行より前の時刻です: {line}"),
    "evidence-line": ("error", "Evidence line {number} does not have 3 parts: {line}",
                      "裏付け {number} の行が 3 つに分かれていません: {line}"),
    "evidence-source": ("error", "The source file {source} of evidence line {number} does not exist",
                        "裏付け {number} の出典のファイル {source} がありません"),
    "evidence-place": ("error", "The source {source} of evidence line {number} cannot be used (a file outside the "
                       "project, or an item or session file)",
                       "裏付け {number} の出典 {source} は使えません（プロジェクトの外のファイルか、項目・セッションの"
                       "ファイルです）"),
    "evidence-unreadable": ("error", "Cannot open the source {source} of evidence line {number} "
                            "(another program may hold it open)",
                            "裏付け {number} の出典 {source} を開けません（ほかのプログラムが開いたままにしていないかを"
                            "確認してください）"),
    "evidence-text": ("error", "\"{text}\" of evidence line {number} is not in the source {source}",
                      "裏付け {number} の「{text}」が、出典 {source} にありません"),
    "session-time": ("error", "The time in `{field}` cannot be read: {value}",
                     "`{field}` の時刻の形式が正しくありません: {value}"),
    "session-order": ("error", "`ended` is earlier than `started`",
                      "`ended` が、`started` より前の時刻です"),
    "session-closed-pair": ("error", "Only one of `ended` and `closed` is written",
                            "`ended` と `closed` の片方だけがあります"),
    "session-closed-value": ("error", "`closed: {value}` cannot be used (`done` or `cut`)",
                             "`closed: {value}` は使えません（`done` か `cut`）"),
    "handover-long": ("error", "The handover has {chars} characters (up to {limit})",
                      "引き継ぎが {chars} 字あります（{limit} 字まで）"),
    "goal-missing": ("error", "`goal.md` does not exist", "`goal.md` がありません"),
    "goal-empty": ("error", "The 1-sentence goal is empty", "目的の 1 文が空です"),
    "goal-edited": ("warning", "The 1-sentence goal is not the goal that its history ends with ({goal}). When the "
                    "goal changes, write it with branchrail goal",
                    "目的の 1 文が、履歴の最後の目的（{goal}）と違います。目的を変えるときは、"
                    "branchrail goal で書いてください"),
    "evidence-none": ("warning", "Done, but there is no evidence line",
                      "完了なのに、裏付けの行がありません"),
    "reason-none": ("warning", "The `{word}` line has no reason",
                    "`{word}` の行に、理由がありません"),
    "question-none": ("warning", "The `ask` line has no question",
                      "`ask` の行に、質問がありません"),
    "decision-none": ("warning", "The line after `ask` does not say what was decided: {line}",
                      "`ask` の次の行に、決めた内容がありません: {line}"),
    "decision-done": ("warning",
                      "The line after `ask` is `done` (write what was decided on 1 line, and `done` on another): {line}",
                      "`ask` の次の行が `done` です（決めた内容の行と、完了の行を分けてください）: {line}"),
    "heading-unknown": ("warning", "The heading `## {heading}` is not in the format (the lines under it are not read)",
                        "仕様にない見出し `## {heading}` があります（その下の行は読み込まれません）"),
    "cut-reason-none": ("warning", "Closed as `cut`, but there is no `- cut:` line",
                        "中断で閉じたのに、`- cut:` の行がありません"),
    "status-mismatch": ("warning", "`status` ({status}) differs from the last status in the history ({last})",
                        "`status` の欄（{status}）が、履歴の最後の状態（{last}）と違います"),
    "history-none": ("warning", "`status` is {status}, but no history line set a status",
                     "`status` の欄が {status} なのに、履歴に状態の行がありません"),
    "children-open": ("warning", "Done or dropped, but these children are neither done nor dropped: {children}",
                      "完了か中止なのに、完了でも中止でもない子があります: {children}"),
    "session-under-closed": ("warning", "The session is in progress under an item that is done or dropped ({parent})",
                             "完了か中止の項目（{parent}）の下で、セッションが進行中です"),
    "history-outside-session": ("warning",
                                "A history line has a time before the start or after the end of session {session}: {line}",
                                "履歴の行の時刻が、セッション {session} の開始より前か、終了より後です: {line}"),
    "artifact-orphan": ("warning", "No item has the same ID as the artifacts folder `{name}`",
                        "成果物のフォルダ `{name}` と同じ ID の項目がありません"),
    "sessions-parallel": ("warning", "Session {other} is also in progress in the same branch ({home})",
                          "同じ枝（{home}）で、セッション {other} も進行中です"),
    "step-doc-long": ("warning", "The step md has {chars} characters (up to {limit})",
                      "ステップの md が {chars} 字あります（{limit} 字まで）"),
    # found by comparing the records with the backup and with the real git (outside.py)
    "history-lost": ("error",
                     "A history line that is in the backup is gone: {line} (put it back: branchrail restore --lines)",
                     "バックアップにある履歴の行が、なくなっています: {line}"
                     "（戻すには、次のコマンドを実行してください: branchrail restore --lines）"),
    "worktree-unrecorded": ("warning", "The worktree `{name}` is not in the records: no session ran there",
                            "ワークツリー `{name}` が、記録にありません（そこで作業したセッションがありません）"),
    "worktree-left": ("warning",
                      "The worktree `{name}` is still there, but every item its sessions updated is dropped "
                      "({sessions})",
                      "ワークツリー `{name}` が残っていますが、そこで作業したセッション（{sessions}）が更新した項目は、"
                      "すべて中止になっています"),
    "worktree-gone": ("warning",
                      "The session is in progress, but its worktree `{name}` is gone. If its work is over, "
                      "close it: branchrail close --by {id} --cut \"<reason>\" --next \"<what to do next>\"",
                      "セッションは進行中ですが、ワークツリー `{name}` がありません。作業が終わっているなら、"
                      "次のコマンドを実行して閉じてください: "
                      "branchrail close --by {id} --cut \"<理由>\" --next \"<次にすること>\""),
    "records-elsewhere": ("warning",
                          "The worktree `{name}` has a folder `{folder}`, named like the records folder, "
                          "with {files} files that git does not track. The records and the artifacts belong in "
                          "`{folder}` of the main worktree, `{first}`",
                          "ワークツリー `{name}` に、記録と同じ名前のフォルダ `{folder}` があり、"
                          "git が追跡していないファイルが {files} 個あります。"
                          "記録と成果物は、メインのワークツリー `{first}` の `{folder}` に置いてください"),
    "commits-unrecorded": ("warning",
                           "The session has updated no item, but its branch `{branch}` has a commit made after "
                           "the session started ({time})",
                           "セッションは項目を 1 つも更新していないのに、ブランチ `{branch}` に、"
                           "セッションの開始より後のコミットがあります（{time}）"),
    "branch-unmerged": ("warning",
                        "Every item the session updated is done or dropped, but its branch `{branch}` is not "
                        "merged into `{into}`",
                        "セッションが更新した項目はすべて終わっているのに、ブランチ `{branch}` が "
                        "`{into}` にマージされていません"),
    "chosen-unmerged": ("warning",
                        "The alternative {id} was chosen and is still open, and its branch `{branch}` is not merged "
                        "into `{into}`. Next, as in step 3 of section 4 of references/worktrees.md in this skill's "
                        "folder: set it done (branchrail set {id} done --evidence ...), then merge it (git merge {branch})",
                        "採用した案 {id} が終わっていないまま、そのブランチ `{branch}` が `{into}` にマージされていません。"
                        "手順は、この skill のフォルダの references/worktrees.ja.md の、選んだ案をマージする節"
                        "（4 節の 3）にあります。案を完了にしてから"
                        "（branchrail set {id} done --evidence ...）、マージしてください（git merge {branch}）"),
    # the data of a comparison page (comparison.py): `ask` stops on them, `check` shows them while the item waits
    "comparison-unreadable": ("warning", "Cannot read the data of the comparison page: {detail}",
                              "比較ページのデータを読み込めません: {detail}"),
    "comparison-field": ("warning", "Comparison page: `{field}` is missing, or its value cannot be used",
                         "比較ページ: `{field}` がないか、値が使えません"),
    "comparison-key": ("warning", "Comparison page: `{field}` is not a field of the data",
                       "比較ページ: `{field}` は、データの欄にありません"),
    "comparison-choose": ("warning", "Comparison page: `choose` is \"{value}\". Write \"one\" (choose 1) or \"some\" "
                          "(they can be combined)",
                          "比較ページ: `choose` が「{value}」です。\"one\"（1 つを選ぶ）か \"some\"（組み合わせられる）に"
                          "してください"),
    "comparison-item": ("warning", "Comparison page: the item {id} of an alternative is not in the records",
                        "比較ページ: 案の項目 {id} が、記録にありません"),
    "comparison-options": ("warning", "Comparison page: there must be 2 or more alternatives besides the way it is now",
                           "比較ページ: 現状のほかに、案が 2 つ以上必要です"),
    "comparison-name": ("warning", "Comparison page: 2 alternatives have the name \"{name}\"",
                        "比較ページ: 「{name}」という名前の案が 2 つあります"),
    "comparison-recommended": ("warning",
                               "Comparison page: {count} alternatives are recommended. Recommend 1 or more, "
                               "and only 1 with `choose = \"one\"`",
                               "比較ページ: 推奨の案が {count} つあります。1 つ以上にし、`choose = \"one\"` なら"
                               " 1 つにしてください"),
    "comparison-now": ("warning", "Comparison page: there is more than 1 way it is now (`now = true`), "
                       "or the way it is now is recommended",
                       "比較ページ: 現状（`now = true`）が 2 つ以上あるか、現状が推奨になっています"),
    "comparison-image-option": ("warning", "Comparison page: the picture's alternative \"{option}\" is not the name "
                                "of an alternative",
                                "比較ページ: 画像の案「{option}」が、案の名前にありません"),
    "comparison-file": ("warning", "Comparison page: the file {file} is not there, or it is outside the project",
                        "比較ページ: ファイル {file} がないか、プロジェクトの外にあります"),
    "comparison-mark": ("warning", "Comparison page: the line {mark} goes out of its picture. Write left, top, width "
                        "and height, as % of the picture",
                        "比較ページ: 枠 {mark} が画像の外に出ています。左・上・幅・高さを、画像に対する % で書いてください"),
    "comparison-mark-sound": ("warning", "Comparison page: the line {mark} is on the sound {file}. Lines go on pictures "
                              "and videos only",
                              "比較ページ: 音のファイル {file} に、枠 {mark} が付いています。"
                              "枠は、画像と動画にだけ付けてください"),
    "comparison-source": ("warning", "Comparison page: the source {source} does not exist in the project",
                          "比較ページ: 出典 {source} が、プロジェクトの中にありません"),
    "comparison-quote": ("warning", "Comparison page: \"{quote}\" is not in the source {source}",
                         "比較ページ: 「{quote}」が、出典 {source} にありません"),
}

# The findings that need the backup or the real git. A copy of the records in a plain folder never has them.
OUTSIDE = ("history-lost", "worktree-unrecorded", "worktree-left", "worktree-gone", "records-elsewhere",
           "commits-unrecorded", "branch-unmerged", "chosen-unmerged")
DRIFT_LABEL = {
    "en": {"worktree-unrecorded": "worktrees not in the records", "worktree-left": "worktrees left "
           "after a drop", "worktree-gone": "sessions in progress whose worktree is gone",
           "records-elsewhere": "worktrees with a folder named like the records",
           "commits-unrecorded": "sessions with commits and no update",
           "branch-unmerged": "finished branches not merged",
           "chosen-unmerged": "branches of chosen alternatives not merged"},
    "ja": {"worktree-unrecorded": "記録にないワークツリー", "worktree-left": "中止したのに残っているワークツリー",
           "worktree-gone": "ワークツリーがない進行中のセッション",
           "records-elsewhere": "記録と同じ名前のフォルダがあるワークツリー",
           "commits-unrecorded": "コミットがあるのに項目の更新がないセッション",
           "branch-unmerged": "完了なのにマージされていないブランチ",
           "chosen-unmerged": "採用した案のマージされていないブランチ"},
}
# the kinds of a branch and of a session are named by what the next command needs: the branch, the session ID
DRIFT_NAME = {"branch-unmerged": "branch", "chosen-unmerged": "branch", "commits-unrecorded": "id",
              "worktree-gone": "id"}

LEVEL = {code: entry[0] for code, entry in _FINDINGS.items()}
TEXT = {"en": {code: entry[1] for code, entry in _FINDINGS.items()},
        "ja": {code: entry[2] for code, entry in _FINDINGS.items()}}


# an evidence line in the records that is wrong can be dropped by its number
DROPPABLE = ("evidence-line", "evidence-source", "evidence-place", "evidence-text")
DROP_HINT = {"en": " (to drop the line: `branchrail edit {id} --drop-evidence {number}`)",
             "ja": "（消すには: `branchrail edit {id} --drop-evidence {number}`）"}    # the command ends at the `


def finding_text(code: str, args: dict, lang: str, hint: bool = True) -> str:
    """What a finding says. `hint=False` leaves out the command that drops an evidence line: a write that stopped
    did not write the line."""
    text = TEXT[lang][code].format(**args)
    if hint and code in DROPPABLE and "id" in args:
        text += DROP_HINT[lang].format(**args)
    return text


def finding_line(finding, lang: str) -> str:
    """1 error or warning as `check` prints it, and `now` under its line of the check."""
    return f"{UI[lang][finding.level]}  {finding.path}  {finding_text(finding.code, finding.args, lang)}  [{finding.code}]"


def kind_line(findings: list, lang: str) -> str:
    """The warnings of 1 kind that git tells (DRIFT_LABEL), as 1 line under the line of the check in `now`: the kind,
    how many, and their places (or the names of DRIFT_NAME). What each one says, and what to do about it, is in `check`."""
    first = findings[0]
    name = DRIFT_NAME.get(first.code)
    return say("now-kind", lang, level=UI[lang][first.level], label=DRIFT_LABEL[lang][first.code], count=len(findings),
               places=say("now-places", lang).join(str(f.args.get(name, f.path)) if name else f.path for f in findings),
               code=first.code)
