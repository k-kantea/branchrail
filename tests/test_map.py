"""Tests for the page of the diagram (plugins/branchrail/skills/branchrail/assets/map.html).

    python -m unittest discover tests

The tests of the text of the template run everywhere. The tests that open a page need Chrome, Chromium or
Edge: the page decides sizes and places in the browser. Without a browser they are skipped, and the skip
says so. BRANCHRAIL_CHROME names the program to use.

Positive controls: 2 boxes put in bad places give counts that are not 0, a style that cuts names short is
counted, an attribute and a style rule that load from outside are counted, and a text of the records that
tries to be HTML stays text. Negative controls: the demo project, a project just made, and the English page
give 0 for every count that must be 0.

The page draws first and counts after that, so the browser is given time before it answers (WAIT_MS).
A frame that is finished starts folded. `?fold=-` opens the page with no frame folded: the page of the
design folds nothing by itself, and the counts of the design are those of the whole diagram.
An arrow goes around a box on the way of its last part. `?around=0` opens the page without that: then
the arrow of a project made for this is over a box (positive control), and the demo is as it was.

What the user chooses from: the 2 alternatives of the demo are side by side with their pictures, and an item
whose mark of alternatives is wrong opens no such panel (negative control). The md files of the alternatives are
side by side with their texts, a table as a table, and a longer one by its name only (positive control); the demo
has none in its alternatives, and its panel shows only the pictures (negative control). A decision written by `pick` is
in the recent decisions, and the demo as it is has none. A repository with the 4 differences from git shows
the 4, and the same repository without them shows 0. A document with a table, code and links is drawn as
those, and what tries to be HTML or a script in it stays text.

A page that stays open reads the stamp beside it: with another stamp there, a page that is seen shows a button, and
a page that nobody sees is loaded again, once (positive controls). With its own stamp there, or with no such file,
the page stays as it is (negative controls).

A long row of branches goes on in the next line: 12 branches after 1 session are 2 lines, with 1 arrow into the
dotted line around them and 1 out of it, and no arrow over a box. The same page with every row in 1 line (`?wrap=0`)
has 2 arrows over boxes (positive control), and 3 branches stay in 1 line, with an arrow each (negative control).

The boxes below the sessions of a frame go on in lines when 1 column of them is higher than 720: 12 unfinished items are
2 columns, and their arrows end at the dotted line around them, 1 of each kind from each box. The same page with ?wrap=0
has them in 1 column with an arrow for each box, as the page was before (positive control), and 5 and 8 items stay in
1 column, with the same page as ?wrap=0 gives (negative control).
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_check import A5_ASK, CHOICE, OPTION, DemoCopy, I, S, both, edit, page_data, write  # noqa: E402
from test_commands import DEMO, GIT, REPO, T0, Temp, call, git, made_at, remove_tree  # noqa: E402
from test_reading import TODAY, Repo  # noqa: E402

import make_branches  # noqa: E402
import make_tall  # noqa: E402
import make_wide  # noqa: E402

from branchrail_lib import diagram, messages  # noqa: E402

MUST_BE_0 = ("over", "overlap", "frame-overlap", "cut", "external")
NASTY = "</script><script>document.body.dataset.ran=1</script><img src=x onerror=\"document.body.dataset.ran=1\">&amp;"
# The line of the page after which what a test adds goes.
ANCHOR = "window.addEventListener('resize',()=>{size();checks();});"
SHAPE = ("$('stat').dataset.shape=JSON.stringify({boxes:[...boxes.values()].map(b=>[b.key,b.kind,b.fr]),"
         "frames:[...frames.values()].map(f=>[f.id,L.get(f.id).depth,L.get(f.id).parent]),"
         "edges:edges.map(e=>[e.a,e.b,e.kind,e.c])});")
OPEN_ALL = "?fold=-"
# Runs when the page has drawn and has not counted yet: the frames that are folded, and whether the counts are there.
EARLY = ("$('stat').dataset.foldedIds=[...frames.values()].filter(f=>folded.has(f.id)).map(f=>f.id).sort().join(',');"
         "$('stat').dataset.early=String($('stat').dataset.arrows===undefined);"
         "requestAnimationFrame(()=>{$('stat').dataset.painted=String($('stat').dataset.arrows===undefined);});")
# The page gets its first frame 16 ms after it asks for one, whatever the browser does. A browser without a window does not
# always paint before it answers: on 1 day it painted in every one of 160 opens, and a little later in 3 of 25.
FRAMES = "<script>window.requestAnimationFrame=f=>setTimeout(()=>f(performance.now()),16);</script>"
# Shows everything from the goal, and goes into every frame once: the most that the limit counted, the most boxes that were
# beside a branch, and the frames inside which a count of the checks is over 0. Then the page is as it opened.
SCAN = ("{const out=[], beside=[], bad=[], d=$('stat').dataset;[ROOT,...IT.filter(x=>x.frame).map(x=>x.id)].forEach(id=>{"
        "setView(id);layout();route();checks();out.push(counted());beside.push(+d.beside);"
        "if(+d.over+ +d.overlap+ +d.frameOverlap+ +d.cut)bad.push(id);});"
        "setView(ROOT);layout();route();fit();"
        "Object.assign(d,{scanViews:out.length,scanMax:Math.max(...out),scanBeside:Math.max(...beside),scanBad:bad.join(' ')});}")
# The branches that are not shown, by the 1 box that stands for them.
OTHERS = "$('stat').dataset.others=[...MORE.values()].map(m=>m.kids.join('+')).join(' ');"
# After the page has done what the URL asks for: what the browser keeps for this file, and what is after # in the URL.
KEPT = ("setTimeout(()=>{Object.assign($('stat').dataset,{hand:localStorage.getItem(KEY+':fold')||'',hash:location.hash,"
        "keys:Object.keys(localStorage).map(k=>k.slice(KEY.length)).sort().join(' '),"
        "foldedIds:[...frames.values()].filter(f=>folded.has(f.id)).map(f=>f.id).sort().join(',')});},1500);")
# After the page has done what the URL asks for: the zoom as it is now, and whether the box that is chosen (of a frame: its
# head) is all on the canvas, in the part that is not under the panel on the right. The place is taken from where the page
# has put the box and the canvas, not from the browser: a browser without a window does not finish a movement. The panel of
# the alternatives lies over the whole canvas: the box is to be seen when it closes.
SEEN = ("setTimeout(()=>{const e=root.querySelector('.box.self,.fhead.self,.box .self'), head=!!e&&e.classList.contains('fhead'),"
        "b=!e?null:head?frames.get(e.parentElement.dataset.br):boxes.get(e.closest('.box').dataset.key), h=head?e.offsetHeight:b&&b.h,"
        "d=$('docs'), right=d.hidden||d.classList.contains('wide')?vp.clientWidth:d.offsetLeft;"
        "Object.assign($('stat').dataset,{seen:String(!!b&&b.x*z+tx>=0&&b.y*z+ty>=0&&(b.x+b.w)*z+tx<=right&&(b.y+h)*z+ty<=vp.clientHeight),"
        "now:z.toFixed(2)});},1500);")
# After the page has done what the URL asks for: how far the screen is zoomed and where it is, as they are now. The page
# writes them into the row at the bottom left only at some moments.
SCREEN = "setTimeout(()=>{$('stat').dataset.screen=[z.toFixed(3),Math.round(tx),Math.round(ty)].join();},1500);"
# For a script that does what a user does, one thing after the other: how far the screen is zoomed and where it is, the
# element of a box, the button that closes the panel, the key Escape, a drag of an element by some pixels (of the canvas
# itself: the canvas is dragged), and a turn of the wheel over the canvas or over another element.
HANDS = ("const cam=()=>[z.toFixed(3),Math.round(tx),Math.round(ty)].join(), box=k=>boxes.get(k).el,"
         "shut=()=>$('docs').querySelector('[data-close]').click(), esc=()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'})),"
         "ev=(t,x,y)=>new PointerEvent(t,{bubbles:true,clientX:x,clientY:y,button:0,pointerId:1,isPrimary:true}),"
         "pull=(el,dx,dy)=>{const r=el.getBoundingClientRect(), x=r.left+12, y=r.top+8;el.dispatchEvent(ev('pointerdown',x,y));"
         "vp.dispatchEvent(ev('pointermove',x+dx/2,y+dy/2));vp.dispatchEvent(ev('pointermove',x+dx,y+dy));vp.dispatchEvent(ev('pointerup',x+dx,y+dy));},"
         "wheel=(o,el)=>{const R=vp.getBoundingClientRect();(el||vp).dispatchEvent(new WheelEvent('wheel',"
         "{bubbles:true,cancelable:true,clientX:R.left+300,clientY:R.top+300,...o}));};")
# For a script that uses the field that finds: open it and type a text into it (the field is emptied first, as by a user who
# types again), press a key in it, what it lists (the items and sessions), and the row of a candidate by what it is about.
FINDING = ("const type=v=>{finder(true);const i=$('fdin');i.value='';i.dispatchEvent(new Event('input'));i.value=v;"
           "i.dispatchEvent(new Event('input'));}, key=(k,o)=>$('fdin').dispatchEvent(new KeyboardEvent('keydown',"
           "{key:k,bubbles:true,cancelable:true,...o})), listed=()=>$('stat').dataset.find,"
           "candidate=r=>[...$('fdl').children].find(e=>FIND.list[+e.dataset.find].e.r===r);")
# For a script that puts the pointer over what can be pressed. Each rule of the styles for an element under the pointer is
# made a rule for the class hov too (rules() makes them again), so that an element is put under the pointer without one.
# probe(name, element, the element that changes) writes into `out` the pointer that the element has, and how it changes under
# the pointer: css (by a rule of the styles), related (the boxes related to it stay bright: the page does it), or same. none:
# the element is not on the page. How an element looks: its background, its colour, its filter and how far it shows.
HOVER = ("const out={}, hov=document.createElement('style');document.head.appendChild(hov);"
         "const rules=()=>{const l=[];for(const sh of document.styleSheets){if(sh.ownerNode===hov)continue;for(const r of sh.cssRules)"
         "if(r.selectorText&&r.selectorText.includes(':hover'))l.push(r.selectorText.replace(/:hover/g,'.hov')+'{'+r.style.cssText+'}');}"
         "hov.textContent=l.join('\\n');};rules();"
         "const looks=e=>{const c=getComputedStyle(e);return [c.backgroundColor,c.color,c.filter,c.opacity].join('|');},"
         "probe=(name,e,t)=>{if(!e){out[name]='none';return;}t=t||e;const was=looks(t), cur=getComputedStyle(e).cursor;e.classList.add('hov');"
         "const is=looks(t);e.classList.remove('hov');let how=was!==is?'css':'same';"
         "if(how==='same'&&!root.classList.contains('focus')){e.dispatchEvent(new MouseEvent('mouseover',{bubbles:true}));"
         "if(root.classList.contains('focus'))how='related';"
         "e.dispatchEvent(new MouseEvent('mouseout',{bubbles:true,relatedTarget:document.body}));}out[name]=cur+' '+how;};")
# After the page has done what the URL asks for, with the diagram inside a branch: the frames above the branch, the frames
# that are folded, the frames that have the mark to fold them, the boxes that are directly in a frame above, the boxes
# beside the branch, the branches that are not shown, the row that the branch is in, the arrows that end at a frame beside
# it, and how far the bottom of the diagram is from the bottom of the canvas (under 0: below it) with the lines of the way
# from the goal (its height over the height of its first button).
INSIDE = ("setTimeout(()=>{const B=[...boxes.values()], all=bounds([...B,...frames.values()]), c=$('crumb');"
          "$('stat').dataset.view=JSON.stringify({up:[...world.querySelectorAll('.frame.up')].map(e=>e.dataset.br),"
          "folded:[...frames.values()].filter(f=>folded.has(f.id)).map(f=>f.id),marks:[...world.querySelectorAll('[data-fold]')].map(e=>e.dataset.fold),"
          "inUp:B.filter(b=>upOf(b.fr)).map(b=>b.key),beside:B.filter(b=>!inVR(b)).map(b=>b.key),"
          "others:[...MORE.values()].map(m=>m.kids.join('+')).join(' '),row:VR===ROOT?[]:(L.get(byId.get(VR).p).bands[0]||{kids:[]}).kids,"
          "toBeside:edges.filter(e=>[e.a,e.b].some(k=>k.startsWith('frame:')&&!within(k.slice(6),VR))).map(e=>[e.a,e.b,e.kind]),"
          "room:Math.round(vp.clientHeight-(all.y+all.h)*z-ty),lines:c.hidden?0:+(c.offsetHeight/c.firstChild.offsetHeight).toFixed(1)});},1500);")
# How many frames each line of each row has (a row of 6 frames in 2 lines of 3: 3+3), by the frame that the row is in.
# How far apart the lines of a row are. Whether each dotted line around a row is 12 from the frames of the row, on the
# page too, and is the only one for its row. Whether each arrow to or from one ends at its top or starts at its bottom.
# How many items and sessions each of those arrows is about. Whether a click on the head of a frame inside a dotted line
# reaches the frame, not the dotted line (a head that is under a button, or off the screen, is not looked at).
LINES = ("{const rows=[...L.values()].flatMap(n=>n.bands.filter(b=>b.t==='row').map(b=>[n.id||'goal',b])), fr=k=>frames.get(k),"
         "bottom=l=>Math.max(...l.map(k=>fr(k).y+fr(k).h)), top=l=>Math.min(...l.map(k=>fr(k).y)), px=v=>v+'px',"
         "ends=edges.filter(e=>AROUNDS.has(e.a)||AROUNDS.has(e.b)), all=[...AROUNDS.values()];"
         "Object.assign($('stat').dataset,{lines:rows.map(([id,b])=>id+':'+b.lines.map(l=>l.length).join('+')).join(' '),"
         "lineGaps:rows.filter(([,b])=>b.lines.length>1).map(([id,b])=>id+':'"
         "+b.lines.slice(1).map((l,i)=>top(l)-bottom(b.lines[i])).join(',')).join(' '),"
         "aroundsFit:String(all.every(g=>{const r=bounds(g.kids.map(fr)), s=g.el.style;"
         "return g.x===r.x-12&&g.y===r.y-12&&g.w===r.w+24&&g.h===r.h+24&&s.left===px(g.x)&&s.top===px(g.y)"
         "&&s.width===px(g.w)&&s.height===px(g.h);})&&world.querySelectorAll('.around').length===all.length),"
         "aroundEnds:String(ends.every(e=>{const n=e.el.getTotalLength(), into=AROUNDS.has(e.b), g=AROUNDS.get(into?e.b:e.a),"
         "p=e.el.getPointAtLength(into?n:0);return Math.abs(p.y-(into?g.y:g.y+g.h))<1&&p.x>g.x&&p.x<g.x+g.w;})),"
         "aroundIds:ends.map(e=>e.kind+':'+e.ids.length).join(' '),"
         "aroundClear:String(all.every(g=>g.kids.every(k=>{const h=fr(k).head.getBoundingClientRect(),"
         "e=document.elementFromPoint(h.left+h.width/2,h.top+5);return !e||!e.classList.contains('around');}))),"
         "aroundAt:all.map(g=>[g.x,g.y,g.w,g.h].join(',')).join(' ')});}")
# The boxes below the sessions of each frame that has 2 or more of them, as they lie on the page. How many boxes each line
# has (the boxes with the same top are 1 line), how far apart the columns and the lines are, and how high the boxes are
# together. Whether they are in their order from the left to the right and from the top down, every line starts at the same
# left edge, they are in the middle of their frame and under the middle of its sessions, and are drawn where the page keeps
# them. Whether each dotted line around such boxes is 12 from them, on the page too, and every dotted line of the page is
# one that the page keeps. Whether each arrow to or from one ends on it. How many items and sessions each of those arrows is about.
CELLS = ("{const fr=[...L.values()].filter(n=>n.col.length>1), px=v=>v+'px', name=n=>n.id||'goal',"
         "lines=n=>[...new Set(n.col.map(q=>q.y))].sort((a,b)=>a-b).map(y=>n.col.filter(q=>q.y===y).sort((a,b)=>a.x-b.x)),"
         "all=[...AROUNDS.values()].filter(g=>g.key.endsWith(':col')), col=g=>L.get(g.key.slice(7,-4)).col,"
         "ends=edges.filter(e=>all.some(g=>g.key===e.a||g.key===e.b));"
         "Object.assign($('stat').dataset,{cells:fr.map(n=>name(n)+':'+lines(n).map(l=>l.length).join('+')).join(' '),"
         "cellGaps:fr.map(n=>{const ls=lines(n);return name(n)+':'"
         "+[...new Set(ls.flatMap(l=>l.slice(1).map((q,i)=>q.x-l[i].x-l[i].w)))].join('/')+','"
         "+[...new Set(ls.slice(1).map((l,i)=>l[0].y-Math.max(...ls[i].map(q=>q.y+q.h))))].join('/');}).join(' '),"
         "cellsHigh:fr.map(n=>name(n)+':'+bounds(n.col).h).join(' '),"
         "cellsPlaced:String(fr.every(n=>{const ls=lines(n), r=bounds(n.col), f=frames.get(n.id), mid=v=>Math.abs(r.x+r.w/2-v)<=1;"
         "return ls.flat().every((q,i)=>q===n.col[i])&&ls.every(l=>l[0].x===ls[0][0].x)&&(!f||mid(f.x+f.w/2))"
         "&&n.bands.filter(b=>b.t==='box').every(b=>mid(b.b.x+b.b.w/2))"
         "&&n.col.every(q=>q.el.style.left===px(q.x)&&q.el.style.top===px(q.y));})),"
         "cellAroundsFit:String(all.every(g=>{const r=bounds(col(g)), s=g.el.style;"
         "return g.x===r.x-12&&g.y===r.y-12&&g.w===r.w+24&&g.h===r.h+24&&s.left===px(g.x)&&s.top===px(g.y)"
         "&&s.width===px(g.w)&&s.height===px(g.h);})&&world.querySelectorAll('.around').length===AROUNDS.size),"
         "cellEnds:String(ends.every(e=>{const n=e.el.getTotalLength(), into=all.some(g=>g.key===e.b), g=AROUNDS.get(into?e.b:e.a),"
         "p=e.el.getPointAtLength(into?n:0), at=(v,w)=>Math.abs(v-w)<1;"
         "return p.x>g.x-1&&p.x<g.x+g.w+1&&p.y>g.y-1&&p.y<g.y+g.h+1&&(at(p.x,g.x)||at(p.x,g.x+g.w)||at(p.y,g.y)||at(p.y,g.y+g.h));})),"
         "cellArrows:ends.map(e=>e.kind+':'+e.ids.length).join(' '),"
         "cellAroundsAt:all.map(g=>[g.x,g.y,g.w,g.h].join(',')).join(' ')});}")
OLD = "?side=0"      # the boxes below the sessions of a frame, also when the sessions are higher than 720
SIDE_ROOM = 36       # from the dotted line around the boxes beside the sessions to the sessions: 48, less the 12 of the line
# The boxes on the left of the sessions, for each frame that has them: how far the sessions are from the
# boxes, how far the boxes are from the left of the frame, the middle of the boxes minus the middle of the last session in
# progress, how far the boxes are below the top of the sessions and above their bottom (below 0: the boxes are higher), and
# the columns. `sideFrom`: the side of its session that each arrow from a session to the dotted line around them leaves from.
BESIDE = ("{const fr=[...L.values()].filter(n=>n.side);Object.assign($('stat').dataset,{sideAt:fr.map(n=>{"
          "const r=bounds(n.col), bs=n.bands.filter(b=>b.t==='box').map(b=>b.b), f=frames.get(n.id),"
          "ss=n.bands.filter(b=>b.s), o=[...ss].reverse().find(b=>b.s.open)||ss[ss.length-1],"
          "top=Math.min(...bs.map(b=>b.y)), bot=Math.max(...bs.map(b=>b.y+b.h));"
          "return n.id+':'+[Math.min(...bs.map(b=>b.x))-(r.x+r.w), r.x-f.x, Math.round(r.y+r.h/2-(o.b.y+o.b.h/2)),"
          "r.y-top, bot-(r.y+r.h), n.cols].join(',');}).join(' '),"
          "sideFrom:edges.filter(e=>e.a.startsWith('ses:')&&/^around:.*:col$/.test(e.b)&&L.get(e.b.slice(7,-4)).side).map(e=>{"
          "const a=boxes.get(e.a), p=e.el.getPointAtLength(0);"
          "return e.a+':'+(Math.abs(p.x-a.x)<1?'left':Math.abs(p.x-a.x-a.w)<1?'right':'other');}).join(' ')});}")
# The arrows from a session into the dotted line around the boxes beside the sessions: the side of the
# session that each leaves from, how far right of the dotted line its upright parts are at the nearest, how far left of the
# sessions and the rows of branches of the frame they are at the nearest (below 0: beside the sessions or in the rows), and
# whether it ends on the right side of the dotted line. `gapOut`: the side of the dotted line that each arrow out of it leaves
# from, by the other end. `crossed`: the arrows that cross another one. `paths`: every arrow
GAPS = ("{const fr=[...L.values()].filter(n=>n.side);Object.assign($('stat').dataset,{gapWays:edges.filter(e=>e.a.startsWith('ses:')"
             "&&fr.some(n=>e.b==='around:'+n.id+':col')).map(e=>{const g=AROUNDS.get(e.b), s=boxes.get(e.a), n=L.get(e.b.slice(7,-4)),"
             "len=e.el.getTotalLength(), ps=[];for(let t=0;t<=len;t+=2)ps.push(e.el.getPointAtLength(t));ps.push(e.el.getPointAtLength(len));"
             "const up=ps.slice(1).filter((p,i)=>Math.abs(p.x-ps[i].x)<0.5&&Math.abs(p.y-ps[i].y)>1.5).map(p=>p.x), r=g.x+g.w, q=ps[ps.length-1],"
             "left=Math.min(...n.bands.map(b=>b.t==='box'?b.b.x:Math.min(...b.kids.map(k=>frames.get(k).x))));"
             "return e.a+':'+[Math.abs(ps[0].x-s.x)<1?'left':'other',up.length?Math.round(Math.min(...up)-r):'-',"
             "up.length?Math.round(left-Math.max(...up)):'-',Math.abs(q.x-r)<1&&q.y>g.y&&q.y<g.y+g.h?'in':'out'].join(',');}).join(' '),"
             "gapOut:edges.filter(e=>fr.some(n=>e.a==='around:'+n.id+':col')).map(e=>{const g=AROUNDS.get(e.a), p=e.el.getPointAtLength(0);"
             "return e.b+':'+(Math.abs(p.x-g.x-g.w)<1?'right':Math.abs(p.x-g.x)<1?'left':'other');}).join(' '),"
             "crossed:edges.filter(e=>BAD.cross.includes(e.el)).map(e=>[e.kind,e.a,e.b].join(' ')).join(' | '),"
             "paths:edges.map(e=>[e.a,e.b,e.el.getAttribute('d')].join(' ')).join(' | ')});}")
# What a test puts into a page that looks for a new diagram.
# The tab is not the one on the screen / it is or is not, as the test says later.
NOT_SEEN = "<script>Object.defineProperty(document,'hidden',{get:()=>true});</script>"
SEEN_OR_NOT = "<script>window.notSeen=false;Object.defineProperty(document,'hidden',{get:()=>window.notSeen});</script>"
# The browser keeps nothing for the tab.
NO_STORAGE = "<script>Object.defineProperty(window,'sessionStorage',{get(){throw new Error('no storage');}});</script>"
# Count how many times the page wants to be loaded again, and load nothing.
RENEWED = "renew=()=>{$('stat').dataset.renewed=(+$('stat').dataset.renewed||0)+1;};"
# How many times this tab has loaded the page (kept for the tab, so a page that is loaded again counts on).
LOADS = ("<script>sessionStorage.setItem('loads',(+sessionStorage.getItem('loads')||0)+1);"
         "document.documentElement.dataset.loads=sessionStorage.getItem('loads');</script>")
# Where the counts and the canvas are: nothing may move when the button of a new diagram appears. And where the button is,
# when it is there: how far from the right edge and from the bottom of the canvas, whether it is all that is in its corner (the
# time is not shown beside it), and whether it lies over the box of the goal. Taken from where the page put them: a browser
# without a window does not finish the movement in which the button appears.
ROW = ("{const c=$('corner'), g=boxes.get('goal'), x=vp.clientWidth-c.offsetLeft-c.offsetWidth, y=vp.clientHeight-c.offsetTop-c.offsetHeight;"
       "Object.assign($('stat').dataset,{row:$('now').offsetHeight+','+Math.round(vp.getBoundingClientRect().top),"
       "button:$('fresh').hidden?'':[x,y,c.offsetWidth===$('fresh').offsetWidth,"
       "c.offsetLeft<(g.x+g.w)*z+tx&&c.offsetLeft+c.offsetWidth>g.x*z+tx&&c.offsetTop<(g.y+g.h)*z+ty&&c.offsetTop+c.offsetHeight>g.y*z+ty].join()});}")
# Where the counts, the legend's button and the buttons lie: over the top of the canvas, which fills the window. `fills`: the
# canvas goes from the top of the window to its bottom. `floats`: the page says how high they are. `below`: the whole diagram
# starts under them. The places of the diagram are taken from where the page has put it, not from the browser.
OVER_TOP = ("{const n=$('now').getBoundingClientRect(), v=vp.getBoundingClientRect(), b=bounds([...boxes.values(),...frames.values()]);"
            "Object.assign($('stat').dataset,{fills:String(Math.round(v.top)===0&&Math.round(v.height)===window.innerHeight),"
            "floatsAre:String(+$('stat').dataset.floats===Math.round(n.bottom-v.top)&&n.top>v.top),"
            "below:String(b.y*z+ty>=+$('stat').dataset.floats),groups:[...$('now').children].map(e=>e.className).join('|'),"
            "tools:String(!!$('tools').closest('.now .side')&&!vp.contains($('tools')))});}")
# How much the words of each mark stand out from what is behind them: the least of all marks, and how many marks there are.
# What is behind a mark is its own colour over the colours of what it is in. A colour is read as the browser computed it.
CONTRAST = ("{const rgba=s=>{const n=s.match(/[\\d.]+/g).map(Number), f=s.startsWith('color(')?255:1;"
            "return [n[0]*f,n[1]*f,n[2]*f,n[3]===undefined?1:n[3]];},"
            "on=(top,under)=>[0,1,2].map(i=>top[i]*top[3]+under[i]*(1-top[3])).concat(1),"
            "behind=e=>{const chain=[];for(let p=e;p;p=p.parentElement)chain.unshift(p);"
            "return chain.reduce((c,p)=>on(rgba(getComputedStyle(p).backgroundColor),c),[255,255,255,1]);},"
            "lum=c=>{const f=v=>{v/=255;return v<=0.03928?v/12.92:((v+0.055)/1.055)**2.4;};return 0.2126*f(c[0])+0.7152*f(c[1])+0.0722*f(c[2]);},"
            "ratio=e=>{const b=behind(e), l1=lum(on(rgba(getComputedStyle(e).color),b)), l2=lum(b);"
            "return (Math.max(l1,l2)+0.05)/(Math.min(l1,l2)+0.05);}, marks=[...root.querySelectorAll('.m')];"
            "Object.assign($('stat').dataset,{contrast:Math.min(...marks.map(ratio)).toFixed(2),marks:marks.length});}")
# With a box chosen: how bright the arrows of the legend are, how bright an arrow of the diagram that is not related is, and
# what the button of the way around has (its classes, and whether it says that it is pressed).
CHOSEN = ("Object.assign($('stat').dataset,{legendArrows:[...$('foot').querySelectorAll('.edge')].map(e=>getComputedStyle(e).opacity).join(' '),"
          "dimmed:getComputedStyle(world.querySelector('.edge:not(.on)')).opacity,"
          "aroundButton:tool('around').className+'|'+tool('around').getAttribute('aria-pressed')});")
# How the counts and the buttons lie: in how many lines (the group of the buttons starts as high as the counts, or lower),
# which of the names of the counts are not shown, and what each count says when the pointer is on it and to a screen reader.
TOP_LINE = ("{const chips=[...$('counts').querySelectorAll('.chip')], shown=e=>getComputedStyle(e.querySelector('span')).display!=='none';"
            "Object.assign($('stat').dataset,{topLines:$('now').querySelector('.side').offsetTop===$('counts').offsetTop?1:2,"
            "topClass:$('now').className,unnamed:chips.filter(e=>!shown(e)).map(e=>e.dataset.chip).join(' '),"
            "stepWords:String(getComputedStyle($('counts').querySelector('.steps .lab')).display!=='none'),"
            "said:chips.map(e=>e.title+'='+e.getAttribute('aria-label')).join('|')});}")
# Where the legend is: its right edge at the right edge of the group of the buttons, 8 below that group. Whether all of it
# is on the canvas, 8 or more from the edges. In how many columns its 2 parts are, how high its highest row is (a row that
# is squeezed takes 2 lines), and whether it has more than it shows (then it is moved up and down inside itself).
LEGEND_AT = ("{const lg=$('foot'), f=lg.getBoundingClientRect(), s=$('lgbtn').closest('.grp').getBoundingClientRect(), R=root.getBoundingClientRect();"
             "Object.assign($('stat').dataset,{legendAt:[Math.round(f.right-s.right),Math.round(f.top-s.bottom)].join(','),"
             "legendIn:String(f.left>=R.left+8&&f.top>=R.top+8&&f.right<=R.right-8&&f.bottom<=R.bottom-8),"
             "legendCols:new Set([...lg.querySelectorAll('.lgc')].map(e=>e.offsetLeft)).size,"
             "legendRow:Math.max(...[...lg.querySelectorAll('.lg')].map(e=>e.offsetHeight)),"
             "legendMore:String(lg.scrollHeight>lg.clientHeight+1)});}")
# The page is as narrow as a window of 380 px.
NARROW = "<style>body{width:380px}</style>"
# The computer is set to show less movement, or is not: whatever it really is set to.
LESS_MOVEMENT = "<script>window.matchMedia=()=>({matches:true});</script>"
USUAL_MOVEMENT = "<script>window.matchMedia=()=>({matches:false});</script>"


def find_browser() -> str | None:
    """A browser that can run without a window, or None."""
    named = os.environ.get("BRANCHRAIL_CHROME")
    if named:
        return named if Path(named).is_file() else None
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    places = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    for folder in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if os.environ.get(folder):
            places += [str(Path(os.environ[folder]) / "Google" / "Chrome" / "Application" / "chrome.exe"),
                       str(Path(os.environ[folder]) / "Microsoft" / "Edge" / "Application" / "msedge.exe")]
    return next((place for place in places if Path(place).is_file()), None)


BROWSER = find_browser()
WAIT_MS = 5000          # the page counts after it has drawn: the browser lets this much time of the page pass before it answers
WIDE_SCREEN = (1295, 850)   # the window whose page is 1273 x 752: a browser that fills a screen 1920 wide at 150 %
NO_BROWSER = "no Chrome, Chromium or Edge was found: the tests that open the page of the diagram did not run"


def page_size(window: tuple[int, int]) -> list[str]:
    """The arguments that give the browser a page of the size that a window of `window` has, on every computer.

    A browser without a window still draws the page inside a frame, and the frame is as thick as the scaling of the
    screen of the computer makes it: the page of a window of 1280 x 900 is 1258 x 802 at 150 %, and 1264 x 805 at
    100 % (measured with Chrome 158 on Windows 11). So the page is opened full screen, without a frame,
    on a screen of the size of the page. That size is the page of the window at 150 %, where the values of the tests
    were measured: 22 px narrower and 98 px lower, and never narrower than 512 px (it held for 10 sizes of windows)."""
    width, height = max(window[0] - 22, 512), window[1] - 98
    return [f"--screen-info={{{width}x{height}}}", "--start-fullscreen"]


def opened(page: Path, query: str = "", size: tuple[int, int] = (1280, 900), shot: Path | None = None) -> str:
    """The page as the browser has it after its script ran, in a window of `size`. `shot` also writes a picture of it.

    The browser writes its temporary files into its own folder, which goes away at the end: without that, each
    run leaves files in the temporary folder of the computer."""
    with tempfile.TemporaryDirectory(prefix="branchrail-chrome-", ignore_cleanup_errors=True) as profile:
        command = [BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
                   f"--user-data-dir={profile}", *page_size(size), f"--virtual-time-budget={WAIT_MS}"]
        own = own_temp(profile)
        if shot is not None:
            subprocess.run([*command, f"--screenshot={shot}", page.as_uri() + query], stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=180, check=False, env=own)
        done = subprocess.run([*command, "--dump-dom", page.as_uri() + query], stdin=subprocess.DEVNULL,
                              capture_output=True, timeout=180, check=False, env=own)
    return done.stdout.decode("utf-8", errors="replace")


def own_temp(folder: str | Path) -> dict[str, str]:
    """The environment for a browser that keeps its temporary files in `folder`."""
    return {**os.environ, "TEMP": str(folder), "TMP": str(folder), "TMPDIR": str(folder)}


def stat(dom: str) -> dict[str, str]:
    """What the page counted: the data- attributes of the row at the bottom left."""
    tag = re.search(r'<div class="stat[^"]*" id="stat"[^>]*>', dom)
    return {name: html.unescape(value) for name, value in re.findall(r'data-([a-z-]+)="([^"]*)"', tag.group(0))} if tag else {}


def drawn(dom: str) -> str:
    """What is on the screen: the page without its data and its code, which hold the pictures of the buttons as text."""
    return dom.split("<script")[0]


def canvas(dom: str) -> str:
    """The same, for a page with a script added to its head: the canvas and what is on it, from the diagram to the row of the counts."""
    return dom.split('id="world"')[1].split('id="branchrail-data"')[0]


def side(dom: str) -> str:
    """The panel on the right, as the page has it."""
    return drawn(dom).split('id="docs"')[1].split('id="stat"')[0]


DETAILS = '<div class="det">'


def nav(at: int, total: int, before: str = "前へ", after: str = "次へ") -> str:
    """The buttons to the rows before and after, beside the button back to a list, as the page has them for row `at`."""
    off = lambda shut: ' disabled=""' if shut else ""        # noqa: E731
    return (f'<span class="nav"><button data-step="-1"{off(at == 1)}>{before}</button><span>{at} / {total}</span>'
            f'<button data-step="1"{off(at == total)}>{after}</button></span>')


def details(dom: str) -> str:
    """The details of the box that was clicked, as the panel on the right has them. Empty: the panel shows none, or is closed
    (a panel that is closed keeps what it showed last)."""
    panel = side(dom)
    return panel.split(DETAILS)[1] if DETAILS in panel and not panel.startswith(' hidden=""') else ""


def chosen(dom: str) -> list[str]:
    """The boxes, the rows inside boxes and the heads of frames that are marked as chosen, by what they are about."""
    return re.findall(r'<div class="[^"]*\bself\b[^"]*"[^>]* data-ref="([^"]+)"', canvas(dom))


def around_button(dom: str) -> dict[str, str]:
    """The button of the way around as the page shows it: its attributes, and the picture in it."""
    tag = re.search(r'<button data-act="around"([^>]*)><svg class="([a-z-]+)"', dom)
    return {"class": "", **dict(re.findall(r'([a-z-]+)="([^"]*)"', tag.group(1))), "picture": tag.group(2)}


def counts(dom: str, names: tuple[str, ...] = MUST_BE_0) -> dict[str, int]:
    found = stat(dom)
    return {name: int(found[name]) if name in found else -1 for name in names}


def with_added(page: Path, script: str = "", head: str = "", body: str = "") -> Path:
    """A copy of a built page beside it, with a line added to its script, or elements to its head or body.

    Every copy of a page has the same name: a second one is written over the first."""
    text = page.read_text(encoding="utf-8")
    if script:
        assert text.count(ANCHOR) == 1
        text = text.replace(ANCHOR, ANCHOR + "\n" + script)
    assert text.count("</head>\n<body>\n") == 1
    text = text.replace("</head>\n<body>\n", head + "</head>\n<body>\n" + body, 1)
    out = page.with_name("added-" + page.name)
    out.write_text(text, encoding="utf-8", newline="\n")
    return out


def later(script: str) -> str:
    """The same lines, run after the page has done what the URL asks for."""
    return "setTimeout(()=>{" + script + "},1500);"


def sooner(script: str) -> str:
    """The same lines, run after the page has done what the URL asks for, and before KEPT and SEEN look at it."""
    return "setTimeout(()=>{" + script + "},1000);"


def shape(dom: str) -> dict:
    """The boxes (with their kind and frame), the frames (with their depth and parent) and the arrows of a page."""
    return json.loads(stat(dom)["shape"])


# An item below the alternative D2-1, and a picture for it.
BELOW = ("---\nid: D2-1-1\ntitle: 下の項目\nparent: \"[[D2-1]]\"\nstatus: doing\nafter: []\nnext:\n---\n\n"
         "## History\n- 2026-11-12T09:30+09:00 画面02 doing\n")
PICTURE = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 20"><rect width="40" height="20" fill="#888888"/></svg>\n'

# The data of the comparison page of D2 (the one of the tests of the comparison page), and the question that it is asked with.
PAGE_OF_D2 = Path(__file__).resolve().parent / "comparison"
ASK_D2 = ("ask", "D2", "検索の結果に、該当の箇所をどう出すか", "推奨は案 D2-1", "--by", "画面02", "--at", "2026-11-12T12:00+09:00")


def with_pages(root: Path) -> Path:
    """Give 2 items of a copy of the demo a comparison page: A5, which waits on the question of its data, and D2, whose
    children are alternatives and which is asked the question of its data here."""
    page_data()(root)
    folder = root / "branchrail" / "artifacts" / "D2"
    folder.mkdir()
    shutil.copy(PAGE_OF_D2 / "comparison.toml", folder / "comparison.toml")
    shutil.copy(PAGE_OF_D2 / "screen-test.md", root / "docs" / "screen-test.md")
    code, out, err = call(root, *ASK_D2)
    assert code == 0 and "比較ページ: branchrail/artifacts/D2/comparison.html" in out, (out, err)
    return root


# An md that an alternative has: a heading, a paragraph, a table and a list.
MEASURED = ("# 測った値\n\n2 行で出す案の値である。\n\n| 指標 | 値 |\n|---|---|\n| 1 件の時間 | 0.42 秒 |\n| 画面の高さ | 2 行 |\n\n"
            "- 長い文書では、前後の行が切れる\n")

# A document that has what a CLAUDE.md has: a table, code, lists inside lists, links. And what must stay text.
DOCUMENT = """# 決まり

**太字**の文と `コード **そのまま**` と [外のページ](https://example.com/a?b=1&c=2) と [中の文書](docs/design.md)。

| 列 A | 列 B |
|---|---|
| a \\| b | **強い** |
| 2 行目 | <b>x</b> |
| 3 行目 | |

```
branchrail now
  <i>字下げ</i> | **x**
- 箇条書きではない
```

1. 一つ目
2. 二つ目
   - 中の箇条書き
   続きの行
- 別の箇条書き

> 引用の文
> 2 行目

---

[危ない](javascript:alert) と <script>document.body.dataset.ran=1</script>
"""


# ---------------------------------------------------------------- the text of the template

class Template(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.text = diagram.TEMPLATE.read_text(encoding="utf-8")

    def test_it_has_the_1_place_for_the_data(self) -> None:
        self.assertEqual(self.text.count(diagram.SLOT), 1)
        self.assertEqual(self.text.count(ANCHOR), 1)

    def test_every_text_it_asks_for_is_there_in_both_languages(self) -> None:
        asked = set(re.findall(r"\bsayH?\('([a-z0-9-]+)'", self.text))
        self.assertEqual(sorted(asked - set(messages.MAP["en"])), [])
        quoted = set(re.findall(r"'([a-z0-9-]+)'", self.text))
        self.assertEqual(sorted(set(messages.MAP["en"]) - quoted), [])               # no text that the page never shows
        self.assertEqual(set(messages.MAP["en"]), set(messages.MAP["ja"]))
        self.assertEqual((len(asked), len(messages.MAP["en"])), (134, 176))

    def test_both_languages_fill_in_the_same_names(self) -> None:
        names = lambda text: sorted(re.findall(r"\{(\w+)\}", text))                                 # noqa: E731
        for key, english in messages.MAP["en"].items():
            with self.subTest(key):
                self.assertEqual(names(english), names(messages.MAP["ja"][key]))
                given = re.search(r"\bsayH?\('" + key + r"',\{([^}]*)\}", self.text)
                if key == "failed":                  # shown when the page could not start: it is filled in without `say`
                    self.assertIn("UI.failed||'The map could not be drawn: {error}').replace('{error}'", self.text)
                elif key == "failed-ask":            # under it, the words to hand to the AI
                    self.assertIn("make the map '\n    +'again with branchrail build').replace('{error}',()=>what);", self.text)
                elif names(english):
                    self.assertIsNotNone(given, "the page gives no values")
                    passed = {part.split(":")[0].strip() for part in given.group(1).split(",")}
                    self.assertEqual(sorted(set(names(english)) - passed), [])

    def test_it_loads_nothing_from_outside(self) -> None:
        """What it loads is the pictures of the artifacts, files in the folder beside the folder of the page, and the stamp beside the page."""
        loading = re.findall(r"""<(?:script|img|iframe|link|embed|object|source|video|audio)\b[^>]*\b(?:src|href|data)\s*=("[^"]*")""",
                             self.text)
        self.assertEqual(loading, ['"${esc(art(f))}"'] * 3)   # the small picture, the picture of an alternative, and the same over the others
        self.assertIn("const art=f=>'../artifacts/'+f.split('/').map(encodeURIComponent).join('/')", self.text)
        self.assertEqual(re.findall(r"\.src=([^;]+);", self.text), ["BUILT+'?'+Date.now()"])        # the only file the script asks for
        self.assertEqual(re.findall(r"\bBUILT='([^']*)'", self.text), [diagram.BUILT_NAME])
        self.assertEqual((self.text.count("createElement('script')"), self.text.count("fetch("), self.text.count("XMLHttpRequest")),
                         (1, 0, 0))
        self.assertEqual(re.findall(r"@import\s|url\(\s*[\"']?\s*(?:https?:)?//", self.text.split("<script>")[0]), [])
        # the namespace of SVG, the 2 patterns that look for loading, and the pattern of a link to the web in a document
        self.assertEqual(self.text.count("http"), 4)

    def test_it_is_written_as_it_is_read(self) -> None:
        """No escape of a character by its number, and none of the 2 line separators: an editor may turn one into the other."""
        self.assertNotRegex(self.text, r"\\u[0-9a-fA-F]{4}")
        self.assertEqual([ch for ch in (chr(0x2028), chr(0x2029)) if ch in self.text], [])


# ---------------------------------------------------------------- the page in a browser

def built(root: Path, *more: str, lang: str = "ja") -> Path:
    code, out, err = call(root, "build", *more, lang=lang)
    assert code == 0, (out, err)
    return root / "branchrail" / "_out" / "map.html"


SIZE_OF_PAGE = ("<!doctype html><html><head><meta charset='utf-8'></head><body><div id='size'></div><script>"
                "document.getElementById('size').textContent=innerWidth+'x'+innerHeight;</script></body></html>")


SCALING = ("import ctypes, ctypes.wintypes as w; u, s = ctypes.windll.user32, ctypes.windll.shcore; "
           "s.SetProcessDpiAwareness(2); u.MonitorFromPoint.restype = ctypes.c_void_p; "
           "u.MonitorFromPoint.argtypes = (w.POINT, w.DWORD); x, y = w.UINT(), w.UINT(); "
           "s.GetDpiForMonitor.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(w.UINT), ctypes.POINTER(w.UINT)); "
           "s.GetDpiForMonitor(u.MonitorFromPoint(w.POINT(0, 0), 1), 0, ctypes.byref(x), ctypes.byref(y)); print(x.value)")


def scaling_of_the_screen() -> int | None:
    """The scaling of the screen in %, as the browser sees it now, on Windows. None elsewhere, or when it cannot be read.

    It is asked of the screen itself, in a process that sees each screen as it is (the browser does too). The setting
    of the user (AppliedDPI) can say 150 % while the screen is at 100 %: once the screen was 1024 x 768 at
    96 dpi, and the setting said 144.
    """
    if os.name != "nt":
        return None
    try:
        done = subprocess.run([sys.executable, "-c", SCALING], capture_output=True, text=True, timeout=30,
                              stdin=subprocess.DEVNULL)
        return round(int(done.stdout.strip()) * 100 / 96) if done.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


@unittest.skipUnless(BROWSER, NO_BROWSER)
class PageOfTheSameSizeOnEveryScreen(Temp):
    """The page has the same size, whatever the scaling of the screen of the computer is.

    On Windows, the setting of compatibility DpiUnaware (__COMPAT_LAYER) makes the browser see a screen at 100 %.
    Negative control: the page that `opened` gives is the size of the page of the window at 150 %, with and without that
    setting. Positive control: a window of the size alone (as the tests opened the page before 2026-11-20) has a page
    of another size with that setting, when the screen of the computer is not at 100 %."""
    def size(self, command: list[str], page: Path, setting: dict[str, str]) -> str:
        """The size of the page. The setting of compatibility is only `setting`: the tests may run with one of their own."""
        with tempfile.TemporaryDirectory(prefix="branchrail-chrome-", ignore_cleanup_errors=True) as profile:
            env = {name: value for name, value in own_temp(profile).items() if name.upper() != "__COMPAT_LAYER"}
            done = subprocess.run([*command, f"--user-data-dir={profile}", "--dump-dom", page.as_uri()], stdin=subprocess.DEVNULL,
                                  capture_output=True, timeout=180, check=False, env={**env, **setting})
        found = re.search(r'<div id="size">(\d+x\d+)</div>', done.stdout.decode("utf-8", errors="replace"))
        return found.group(1) if found else ""

    def test_the_page_does_not_change_with_the_scaling_of_the_screen(self) -> None:
        page = self.tmp / "size.html"
        page.write_text(SIZE_OF_PAGE, encoding="utf-8", newline="\n")
        start = [BROWSER, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars", "--virtual-time-budget=500"]
        settings = ({}, {"__COMPAT_LAYER": "DpiUnaware"})
        for window, expected in (((1280, 900), "1258x802"), ((1920, 1080), "1898x982"), ((500, 800), "512x702")):
            with self.subTest(window):
                self.assertEqual([self.size([*start, *page_size(window)], page, setting) for setting in settings], [expected] * 2)
        scaling = scaling_of_the_screen()
        if scaling in (None, 100):
            self.skipTest(f"the screen is at {scaling} %: the positive control needs a Windows screen that is not at 100 %")
        before = [self.size([*start, "--window-size=1280,900"], page, setting) for setting in settings]
        self.assertNotEqual(before[0], before[1], f"the screen is at {scaling} %")


@unittest.skipUnless(BROWSER, NO_BROWSER)
class PageOfTheDemo(DemoCopy):
    def test_nothing_overlaps_and_nothing_is_cut(self) -> None:
        page = built(self.fresh(), "--at", TODAY)
        dom = opened(page, OPEN_ALL)
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        self.assertEqual(counts(dom, ("arrows", "cross", "boxes", "frames", "depth", "sessions", "steps", "folded", "arounds")),
                         {"arrows": 28, "cross": 1, "boxes": 47, "frames": 14, "depth": 4, "sessions": 16, "steps": 4,
                          "folded": 0, "arounds": 0})
        self.assertRegex(dom, r'<div class="stat[^"]*" id="stat"[^>]*>')
        self.assertIn('<html lang="ja">', dom)
        self.assertIn("図を作成した日時: 2026-11-13 09:00", dom)
        for act, name, picture in (("fit", "全体を表示", "ic-fit"), ("reset", "自動配置に戻す", "ic-reset")):
            self.assertIn(f'<button data-act="{act}" title="{name}" aria-label="{name}"><svg class="{picture}"', dom)
        self.assertEqual([drawn(dom).count(f'<svg class="{picture}"') for picture in ("ic-fit", "ic-reset", "ic-around")],
                         [1, 1, 1])
        names = ("arrows", "cross", "boxes", "frames", "around", *MUST_BE_0)
        self.assertEqual(counts(opened(page, OPEN_ALL + "&around=0"), names),         # no box is on the way of an arrow here
                         {**counts(dom, names), "around": 0})

    def test_the_row_shows_the_mistakes_only_and_not_the_arrows_that_cross(self) -> None:
        """The arrows that cross are counted, and not shown, as 0 is not asked of them. The demo
        has 1 crossing and no mistake: the row stays hidden. With ?break=1 it has the 2 kinds of mistakes there are,
        and the crossings are still counted."""
        page = built(self.fresh(), "--at", TODAY)

        def row(dom: str) -> tuple[str, str]:
            tag = re.search(r'<div class="stat[^"]*" id="stat"[^>]*>', dom)
            return tag.group(0), dom[tag.end():].split("</div>")[0]
        dom = opened(page, OPEN_ALL)
        tag, inside = row(dom)
        self.assertEqual((counts(dom, ("cross",)), 'hidden=""' in tag, inside), ({"cross": 1}, True, ""))
        broken = opened(page, OPEN_ALL + "&break=1")
        tag, inside = row(broken)
        self.assertEqual(re.findall(r'<button data-k="([A-Za-z]+)"', inside), ["overlap", "frameOverlap"])
        self.assertEqual((counts(broken, ("overlap", "frame-overlap", "cross")), 'hidden=""' in tag),
                         ({"overlap": 1, "frame-overlap": 4, "cross": 3}, False))
        self.assertIn("重なった箱 <b class=\"n\">1</b>", inside)
        self.assertNotIn("交差", inside)

    def test_a_bar_leaves_out_the_dropped_items_and_the_counts_name_them(self) -> None:
        """設計 (S2): 3 done and 1 dropped, so its bar is all green. 準備 (S1) has nothing dropped: its counts are as before."""
        dom = opened(built(self.fresh(), "--at", TODAY), OPEN_ALL)
        heads = {ref: (bar, cnt) for ref, bar, cnt in re.findall(
            r'data-ref="i:(S1|S2)">(?:(?!data-ref=).)*?<div class="bar">(.*?)</div><div class="cnt">(.*?)</div>', dom)}
        self.assertEqual(heads, {"S1": ('<i style="flex:2;background:var(--hr-done)"></i>', "完了 2・残り 0"),
                                 "S2": ('<i style="flex:3;background:var(--hr-done)"></i>', "完了 3・中止 1・残り 0")})

    def test_as_it_opens_the_finished_frames_are_folded(self) -> None:
        """The 2 steps that are done, with everything in them closed and no session in progress: 準備 and 設計."""
        dom = opened(with_added(built(self.fresh(), "--at", TODAY), script=EARLY))
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual(found["folded-ids"], "S1,S2")
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        self.assertEqual(counts(dom, ("arrows", "cross", "boxes", "frames", "folded")),
                         {"arrows": 27, "cross": 1, "boxes": 44, "frames": 14, "folded": 2})

    def test_a_frame_that_is_not_finished_is_not_folded(self) -> None:
        for name, change, folded in (
                ("a session in it is in progress",
                 edit(S + "準備01.md", "ended: 2026-10-26T11:40+09:00\nclosed: done", "ended:\nclosed:"), "S2"),
                ("an item in it is not closed", edit(I + "S2-1.md", "status: done", "status: doing"), "S1"),
                ("the frame itself is not closed", edit(I + "S1.md", "status: done", "status: doing"), "S2"),
                ("a frame deep inside is finished too", both(*(edit(I + f"{item}.md", "status: doing", "status: done")
                                                              for item in ("B2", "B2-2", "B2-2-2"))), "S1,S2")):
            with self.subTest(name):
                root = self.fresh()
                change(root)
                self.assertEqual(stat(opened(with_added(built(root, "--at", TODAY), script=EARLY)))["folded-ids"], folded)

    def test_a_frame_folded_or_opened_by_hand_stays_as_it_was_left(self) -> None:
        """What was done by hand is kept in the browser. It comes before the rule of the finished frames."""
        page = built(self.fresh(), "--at", TODAY)
        kept = "<script>localStorage.setItem('branchrail-map:'+location.pathname+':fold','{\"S1\":0,\"B2\":1}')</script>"
        self.assertEqual(stat(opened(with_added(page, script=EARLY, head=kept)))["folded-ids"], "B2,S2")
        step = "<script>localStorage.setItem('branchrail-map:'+location.pathname+':fold','{\"S3\":1}')</script>"
        self.assertEqual(stat(opened(with_added(page, script=EARLY, head=step)))["folded-ids"], "S1,S2,S3")   # directly under the goal
        read ="setTimeout(()=>{$('stat').dataset.hand=localStorage.getItem(KEY+':fold');},1000);"
        for query, hand, folded in (("?click=" + "[data-fold='S1']", '{"S1":0}', "1"),          # opened by hand
                                    ("?click=" + "[data-fold='B2']", '{"B2":1}', "3")):         # folded by hand
            with self.subTest(query):
                found = stat(opened(with_added(page, script=read), query))
                self.assertEqual((found["hand"], found["folded"]), (hand, folded))

    def test_the_diagram_is_drawn_before_the_counts(self) -> None:
        """When the page is painted for the first time, the diagram is there and the counts are not yet.

        The test gives the page its first frame (FRAMES): without one there is no first paint to look at."""
        found = stat(opened(with_added(built(self.fresh(), "--at", TODAY), script=EARLY, head=FRAMES)))
        self.assertEqual((found["early"], found["painted"]), ("true", "true"))
        self.assertIn("arrows", found)
        self.assertGreaterEqual(int(found["ms-checked"]), int(found["ms-drawn"]))

    def test_a_page_that_is_not_painted_counts_too(self) -> None:
        """A page in a tab that is not shown is never painted. The counts come after a short wait."""
        never = "<script>window.requestAnimationFrame=()=>0;</script>"
        found = stat(opened(with_added(built(self.fresh(), "--at", TODAY), head=never)))
        self.assertNotIn("error", found)
        self.assertEqual((found.get("arrows"), found.get("folded")), ("27", "2"))

    def test_a_failure_in_the_counts_is_shown(self) -> None:
        """The counts are made after the page has started. What goes wrong then is shown as what goes wrong before."""
        dom = opened(with_added(built(self.fresh(), "--at", TODAY), script="edges=[null];"))
        self.assertIn("error", stat(dom))
        self.assertIn('<div class="failed">図を描けませんでした: ', dom)

    def test_arrows_far_from_each_other_are_not_compared_point_by_point(self) -> None:
        """28 arrows are 378 pairs. Only the pairs whose rectangles meet are compared, and the count stays the same."""
        found = counts(opened(built(self.fresh(), "--at", TODAY), OPEN_ALL), ("arrows", "cross", "compared"))
        self.assertEqual((found["arrows"], found["cross"]), (28, 1))
        self.assertLess(found["compared"], 378 // 4)
        self.assertGreaterEqual(found["compared"], 1)

    def test_the_lists_above_are_those_of_the_data(self) -> None:
        dom = opened(built(self.fresh(), "--at", TODAY))
        shown = re.findall(r'data-chip="([a-z]+)"[^>]*>.*?<b>(\d+)</b>', dom)
        self.assertEqual(shown, [("ask", "2"), ("running", "4"), ("stalled", "1"), ("carried", "3"), ("ready", "2"),
                                 ("decided", "0"), ("drift", "0"), ("findings", "1")])
        for chip in ("decided", "drift"):                    # nothing to list: the panel stays closed
            nothing = opened(built(self.fresh(), "--at", TODAY), f"?click=[data-chip='{chip}']")
            self.assertEqual(stat(nothing)[chip], "0")
            self.assertIn('<div class="docs" id="docs" hidden="">', nothing)

    def test_the_counts_and_the_buttons_lie_over_the_top_of_the_canvas(self) -> None:
        """The canvas fills the window. The counts, and the legend's button with the 6 buttons, are 2 groups over its top."""
        page = with_added(built(self.fresh(), "--at", TODAY), script=later(OVER_TOP))
        for size in ((1280, 900), (1440, 900), (1000, 700)):
            with self.subTest(size):
                found = stat(opened(page, "", size))
                self.assertNotIn("error", found)
                self.assertEqual((found["fills"], found["floats-are"], found["below"]), ("true", "true", "true"))
                self.assertEqual((found["groups"], found["tools"]), ("grp counts|grp side", "true"))
                self.assertEqual(counts(opened(page, "", size)), dict.fromkeys(MUST_BE_0, 0))
        narrow, wide = (int(stat(opened(page, "", size))["floats"]) for size in ((1000, 700), (1440, 900)))
        self.assertGreater(narrow, wide)                     # in a narrow window the groups are 2 lines or more: the diagram starts lower

    def test_the_counts_and_the_buttons_are_1_line_when_they_fit(self) -> None:
        """As they are in a wide window. Closer together in a window that is less wide, then without the names of the counts of 0
        and without the words before the name of the current step.

        In a window that is too narrow for that too, they are closer together in 2 lines, and every count has its name.
        The windows are those where the name of the current step leaves each level: a window of 1,600 px is closer
        together, as the words after the counts are shown in a page wider than 1,500 px."""
        page = with_added(built(self.fresh(), "--at", TODAY), script=later(TOP_LINE))
        said = ("判断待ち=判断待ち 2|進行中のセッション=進行中のセッション 4|更新のないセッション=更新のないセッション 1|"
                "未着手のまま持ち越した項目=未着手のまま持ち越した項目 3|着手できる項目=着手できる項目 2|最近の決定=最近の決定 0|git とのずれ=git とのずれ 0|警告=警告 1")
        wide = stat(opened(page, "", (1750, 900)))
        for name, size, fit, lines, classes, unnamed in (("as they are", (1750, 900), "0", "1", "now", ""),
                                                         ("closer together", (1440, 900), "1", "1", "now t1", ""),
                                                         ("without the names of the counts of 0", (1280, 900), "2", "1", "now t1 t2", "decided drift"),
                                                         ("2 lines", (1000, 700), "3", "2", "now t1", "")):
            with self.subTest(name):
                dom = opened(page, "", size)
                found = stat(dom)
                self.assertNotIn("error", found)
                self.assertEqual((found["top-fit"], found["top-lines"], found["top-class"], found["unnamed"], found["said"]),
                                 (fit, lines, classes, unnamed, said))
                self.assertEqual(found["step-words"], str(fit != "2").lower())
                self.assertEqual(found["floats"] == wide["floats"], lines == "1")           # 1 line is as high in every window
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        # the window changes: the counts and the buttons are fitted again
        change = "document.body.style.width='{}px';window.dispatchEvent(new Event('resize'));"
        for width, fit in ((1200, "2"), (1000, "3")):
            narrowed = stat(opened(with_added(built(self.fresh(), "--at", TODAY), script=later(change.format(width) + TOP_LINE)), "", (1440, 900)))
            self.assertEqual((narrowed["top-fit"], narrowed["floats"] == wide["floats"]), (fit, fit != "3"))
        back = "document.body.style.width='';window.dispatchEvent(new Event('resize'));"          # and wide again: as they are
        widened = stat(opened(with_added(built(self.fresh(), "--at", TODAY), script=later(change.format(1100) + back + TOP_LINE)), "", (1750, 900)))
        self.assertEqual((widened["top-fit"], widened["top-class"], widened["unnamed"]), ("0", "now", ""))

    def test_a_count_has_the_mark_of_its_boxes_and_a_count_of_0_is_grey(self) -> None:
        dom = drawn(opened(built(self.fresh(), "--at", TODAY)))
        marks = re.findall(r'<button class="chip ([^"]*)" data-chip="[a-z]+"[^>]*><(?:i|svg) class="([^"]+)"', dom)
        self.assertEqual(marks, [("c-ask", "g g-ask s-ask"), ("c-running", "sg sg-open"), ("c-stalled", "sg sg-stall"),
                                 ("c-carried", "ag"), ("c-ready", "g g-todo s-todo"), ("c-decided zero", "ng"),
                                 ("c-drift zero", "ng"), ("c-findings", "ng hot")])
        self.assertIn('<span>進行中のセッション</span><b>4</b><span class="cx">（4 つが並列）</span></button>', dom)
        self.assertIn('<span>更新のないセッション</span><b>1</b><span class="cx">（4 日間）</span></button>', dom)
        self.assertEqual(dom.count('<i class="sep"></i>'), 2)              # after the current step, and before the recent decisions

    def test_the_legend_is_in_the_upper_right_corner_and_all_of_it_is_on_the_canvas(self) -> None:
        """It opens under the group of the buttons, with its right edge at theirs. In a narrow window its 2 parts go below
        each other, and no row is squeezed. In a window that is also low, it ends above the bottom and is moved inside itself."""
        page = built(self.fresh(), "--at", TODAY)
        query = "?anim=0&click=%23lgbtn"
        wide = stat(opened(with_added(page, script=later(LEGEND_AT)), query, (1440, 900)))
        self.assertNotIn("error", wide)
        self.assertEqual([wide[name] for name in ("legend-at", "legend-in", "legend-cols", "legend-more")], ["0,8", "true", "2", "false"])
        for name, size, cols, more in (("closer together", (1280, 900), "2", "false"), ("the narrowest window", (500, 800), "2", "false")):
            with self.subTest(name):
                found = stat(opened(with_added(page, script=later(LEGEND_AT)), query, size))
                self.assertEqual([found[key] for key in ("legend-at", "legend-in", "legend-cols", "legend-row", "legend-more")],
                                 ["0,8", "true", cols, wide["legend-row"], more])
        for name, size, more in (("narrow", (1280, 900), "false"), ("narrow and low", (1280, 560), "true")):
            with self.subTest(name):
                found = stat(opened(with_added(page, script=later(LEGEND_AT), head=NARROW), query, size))
                self.assertEqual([found[key] for key in ("legend-at", "legend-in", "legend-cols", "legend-row", "legend-more")],
                                 ["0,8", "true", "1", wide["legend-row"], more])
        # the window changes while the legend is open: the legend goes to where the buttons are now
        change = "document.body.style.width='380px';window.dispatchEvent(new Event('resize'));"
        moved = stat(opened(with_added(page, script=later(change + LEGEND_AT)), query))
        self.assertEqual([moved[key] for key in ("legend-at", "legend-in", "legend-cols")], ["0,8", "true", "1"])

    def test_the_legend_opens_under_its_button_and_closes_again(self) -> None:
        page = built(self.fresh(), "--at", TODAY)
        shut = opened(page)
        closed = lambda dom: bool(re.search(r'<div class="foot" id="foot"[^>]* hidden=""', drawn(dom)))     # noqa: E731
        self.assertTrue(closed(shut))
        self.assertIn('<button class="lgbtn" id="lgbtn" aria-expanded="false">凡例</button>', shut)
        self.assertNotIn("legend-open", stat(shut))
        dom = opened(with_added(page, script=later(LEGEND_AT)), "?anim=0&click=%23lgbtn")
        legend = dom.split('<div class="foot" id="foot"')[1].split('<div class="flip"')[0]
        self.assertEqual((stat(dom)["legend-open"], stat(dom)["legend-at"]), ("1", "0,8"))
        self.assertIn('<button class="lgbtn open" id="lgbtn" aria-expanded="true">凡例</button>', dom)
        self.assertEqual(re.findall(r'<div class="lgh">([^<]+)</div>', legend), ["状態", "矢印", "点線の囲み"])
        self.assertEqual(re.findall(r'<i class="g g-[a-z]+(?: claim)?"></i>([^<]+)<', legend),
                         ["未着手", "進行中", "完了", "判断待ち", "保留", "中止", "完了（裏付けなし）"])
        self.assertEqual(re.findall(r'<path class="edge ([a-z]+)"', legend), ["seq", "work", "carry", "dep"])
        self.assertIn('<span class="lg"><i class="ar"></i>折り返して並べた枝や項目のまとまり</span>', legend)
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        press = "vp.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:2}));"
        escape = "document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));"
        inside = "$('foot').dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:2}));"
        for name, state, query, script in (("the button again", "0", "?click=%23lgbtn&click=%23lgbtn", ""),
                                            ("a press on the canvas", "0", "?click=%23lgbtn", later(press)),
                                            ("the key Escape", "0", "?click=%23lgbtn", later(escape)),
                                            ("a press on the legend leaves it open", "1", "?click=%23lgbtn", later(inside))):
            with self.subTest(name):
                again = opened(with_added(page, script=script) if script else page, query)
                self.assertEqual((stat(again)["legend-open"], closed(again)), (state, state == "0"))
        english = drawn(opened(built(self.fresh(), "--at", TODAY, lang="en"), "?click=%23lgbtn"))
        self.assertIn('<button class="lgbtn open" id="lgbtn" aria-expanded="true">Legend</button>', english)
        self.assertEqual(re.findall(r'<div class="lgh">([^<]+)</div>', english), ["Statuses", "Arrows", "Dotted line"])
        self.assertIn('<i class="ar"></i>Branches or items that go on in the next line</span>', english)

    def test_a_chosen_box_leaves_the_legend_and_the_button_of_the_way_around_as_they_are(self) -> None:
        """Choosing a box dims what is not related to it: the arrows of the legend and a button are not part of the diagram."""
        page = with_added(built(self.fresh(), "--at", TODAY), script=later(CHOSEN))
        found = stat(opened(page, "?anim=0&click=.box.card&click=%23lgbtn"))
        self.assertEqual((found["legend-arrows"], found["dimmed"], found["around-button"]), ("1 1 1 1", "0.1", "|true"))
        off = stat(opened(page, "?anim=0&around=0&click=.box.card"))
        self.assertEqual(off["around-button"], "|false")

    def test_the_words_of_every_mark_stand_out_from_what_is_behind_them(self) -> None:
        """4.5 to 1 is the least for small words. The colour of a status alone, as the words of a mark, is below it."""
        page = built(self.fresh(), "--at", TODAY)
        found = stat(opened(with_added(page, script=later(CONTRAST)), OPEN_ALL + "&zoom=1"))
        self.assertGreaterEqual(float(found["contrast"]), 4.5)
        self.assertGreater(int(found["marks"]), 30)
        plain = "<style>.hr .m.num{color:var(--hr-done)}.hr .m.warn{color:var(--hr-warn)}</style>"
        found = stat(opened(with_added(page, script=later(CONTRAST), head=plain), OPEN_ALL + "&zoom=1"))
        self.assertLess(float(found["contrast"]), 4.5)

    def test_what_a_click_closes_leaves_a_copy_that_goes_away(self) -> None:
        """The page has closed it at once. With movement a copy of it stays, without its names, and is gone after the movement."""
        page = built(self.fresh(), "--at", TODAY)
        twice = ("{{const e=root.querySelector(\"{0}\");{1};{1};const g=root.querySelector('.ghost');"
                 "Object.assign($('stat').dataset,{{copies:root.querySelectorAll('.ghost').length,"
                 "named:String(!!g&&(!!g.id||!!g.querySelector('[id],[data-ref]'))),closed:String($('{2}').hidden)}});}}")
        for name, script in (("the panel", twice.format("[data-chip='ask']", "e.click()", "docs")),
                             ("the details of a box", twice.format(".box.card", "press(e)", "docs"))):
            with self.subTest(name):
                dom = opened(with_added(page, script=later(script), head=USUAL_MOVEMENT))
                found = stat(dom)
                self.assertNotIn("error", found)
                self.assertEqual((found["copies"], found["named"], found["closed"], found["ghosts"]), ("1", "false", "true", "1"))
                self.assertEqual(dom.count(' ghost"'), 0)                       # after the movement the copy is gone
                self.assertRegex(dom, r'<div class="hr mo[ "]')
                for control, head, query in (("?anim=0", USUAL_MOVEMENT, "?anim=0"), ("less movement", LESS_MOVEMENT, "")):
                    still = opened(with_added(page, script=later(script), head=head), query)
                    self.assertEqual((stat(still)["copies"], stat(still)["closed"], stat(still).get("ghosts")), ("0", "true", None), control)
                    self.assertNotRegex(still, r'<div class="hr mo[ "]')

    def test_the_boxes_go_to_their_new_places_when_a_frame_is_folded(self) -> None:
        """The page has the new places at once, and the counts are of those. With movement the boxes are drawn on their way there."""
        page = built(self.fresh(), "--at", TODAY)
        fold = ("{press(root.querySelector(\"[data-fold='B2']\"));const on=q=>q.el.style.transition.includes('transform');"
                "Object.assign($('stat').dataset,{moving:[...boxes.values(),...frames.values()].filter(on).length+' of '+(boxes.size+frames.size),"
                "how:boxes.values().next().value.el.style.transition});}")
        end = ("boxes", "arrows", "world-w", "world-h", "zoom", "pan", "folded")
        dom = opened(with_added(page, script=later(fold), head=USUAL_MOVEMENT))
        found = stat(dom)
        self.assertNotIn("error", found)
        moving, of = (int(v) for v in found["moving"].split(" of "))
        self.assertEqual((moving, found["glide-ms"]), (of, "200"))
        self.assertRegex(found["how"], r"^transform 200ms cubic-bezier.*, opacity 200ms")
        self.assertGreater(int(found["glided"]), 0)                                  # some of them are in another place than before
        styles = re.findall(r'<div class="(?:box|frame)[^"]*"[^>]* style="([^"]*)"', dom)
        self.assertEqual(len(styles), of)
        self.assertFalse([s for s in styles if "transition" in s or "transform" in s or "opacity" in s])    # nothing of the movement is left
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        longer = stat(opened(with_added(page, script=later(fold), head=USUAL_MOVEMENT), "?ms=350"))
        self.assertEqual((longer["glide-ms"], longer["how"][:15]), ("350", "transform 350ms"))
        for control, head, query in (("?anim=0", USUAL_MOVEMENT, "?anim=0"), ("less movement", LESS_MOVEMENT, "")):
            still = stat(opened(with_added(page, script=later(fold), head=head), query))
            self.assertEqual((still["moving"], still["how"], still.get("glided"), [still[key] for key in end]),
                             (f"0 of {of}", "", None, [found[key] for key in end]), control)

    def test_a_button_of_the_zoom_moves_the_canvas_in_a_short_movement(self) -> None:
        """The page has the new zoom at once. The canvas is drawn on its way for 200 ms, and a press on it ends that at once."""
        page = built(self.fresh(), "--at", TODAY)
        zoom = ("{const was=z;tool('in').click();Object.assign($('stat').dataset,{during:world.style.transition||'none',grew:(z/was).toFixed(2)});"
                "setTimeout(()=>{$('stat').dataset.after=world.style.transition||'none';},400);}")
        press = "tool('fit').click();vp.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true,button:2}));$('stat').dataset.pressed=world.style.transition||'none';"
        found = stat(opened(with_added(page, script=later(zoom), head=USUAL_MOVEMENT)))
        self.assertNotIn("error", found)
        self.assertRegex(found["during"], r"^transform 200ms cubic-bezier")
        self.assertEqual((found["grew"], found["after"]), ("1.25", "none"))
        self.assertRegex(stat(opened(with_added(page, script=later(zoom), head=USUAL_MOVEMENT), "?ms=350"))["during"], r"^transform 350ms")
        self.assertEqual(stat(opened(with_added(page, script=later(press), head=USUAL_MOVEMENT)))["pressed"], "none")
        for control, head, query in (("?anim=0", USUAL_MOVEMENT, "?anim=0"), ("less movement", LESS_MOVEMENT, "")):
            still = stat(opened(with_added(page, script=later(zoom), head=head), query))
            self.assertEqual((still["during"], still["grew"], still["after"]), ("none", "1.25", "none"), control)

    def test_what_can_be_pressed_follows_1_rule_of_looks(self) -> None:
        """Each kind: its fill as it is, under the pointer and while pressed, by the name of the value
        of the rule (8: 8 % of the colour of the words, and so on). What is open or chosen is black with white words. No kind
        has the blue of "in progress" in any of its states. Positive control: the rules of before (the legend open in grey,
        the candidate in blue, a button of the view in grey under the pointer) are found."""
        steps = later(
            "{" + HANDS + FINDING + "const out={}, mk=document.createElement('style'), q=s=>root.querySelector(s), probe=document.createElement('div');"
            "document.head.appendChild(mk);root.appendChild(probe);const l=[];for(const sh of document.styleSheets){if(sh.ownerNode===mk)continue;"
            "for(const r of sh.cssRules)if(r.selectorText&&/:hover|:active/.test(r.selectorText))"
            "l.push(r.selectorText.replace(/:hover/g,'.hov').replace(/:active/g,'.dwn')+'{'+r.style.cssText+'}');}mk.textContent=l.join('\\n');"
            "const val=v=>{probe.style.background=v;return getComputedStyle(probe).backgroundColor;}, ref={};"
            "[['none','transparent'],['grey','var(--accent,rgba(118,118,128,.14))'],['8','var(--hr-hover)'],['14','var(--hr-down)'],"
            "['20','var(--hr-down-fill)'],['black','var(--foreground,#1d1d1f)'],['84','var(--hr-on-hover)'],['72','var(--hr-on-down)'],"
            "['ask12','color-mix(in srgb,var(--hr-ask) 12%,transparent)'],['ask20','color-mix(in srgb,var(--hr-ask) 20%,transparent)'],"
            "['ask28','color-mix(in srgb,var(--hr-ask) 28%,transparent)']].forEach(([n,v])=>{const c=val(v);if(!(c in ref))ref[c]=n;});"
            "const name=v=>ref[v]||('other '+v), all=[];"
            "const look=(n,e,on)=>{if(!e){out[n]='none';return;}if(on)on[0](e);const s=()=>getComputedStyle(e), a=s().backgroundColor, w=s().color;"
            "e.classList.add('hov');const b=s().backgroundColor;e.classList.add('dwn');const c=s().backgroundColor;e.classList.remove('hov','dwn');"
            "all.push(a,b,c,w,s().boxShadow,s().borderTopColor);out[n]=[a,b,c].map(name).join(' > ')+(on?' / '+(w==='rgb(255, 255, 255)'?'white':w):'');if(on)on[1](e);};"
            "const act=c=>[e=>e.classList.add(c),e=>e.classList.remove(c)];"
            "look('a count',q('.chip.c-running'));look('the current step',q('.stepnm'));look('the legend',$('lgbtn'));look('the field that finds',$('fdbtn'));"
            "look('zoom out',q('#tools [data-act=out]'));look('the mark that folds',q('.fold'));look('the row of the checks',q('#stat button'));"
            "look('the finished items',q('.pilebtn'));look('a folded branch',q('.foldbox'));look('the count that waits',q('.chip.c-ask'));"
            "look('the goal',q('.goalbox'));$('fresh').hidden=false;look('the new diagram',$('fresh'));"
            "look('open: a count',q('.chip.c-running'),act('act'));look('open: the count that waits',q('.chip.c-ask'),act('act'));"
            "look('open: the current step',q('.stepnm'),act('act'));look('open: the legend',$('lgbtn'),act('open'));"
            "look('open: the field that finds',$('fdbtn'),act('open'));look('open: the way around',q('#tools [data-act=around]'),[e=>e.setAttribute('aria-pressed','true'),e=>e.setAttribute('aria-pressed',String(AROUND))]);"
            "look('open: the row of the checks',q('#stat button'),act('act'));"
            "q(`[data-chip='ask']`).click();look('a row of a list',q('#docs li[data-go]'));look('close',q('#docs .dh button'));look('the link to a comparison page',q('#docs a.pg'));"
            "esc();press(box('item:D2-1'));look('to the alternatives',q('#docs .tocmp'));"
            "esc();press(frames.get('D2').head);look('switch between them',q('#docs .rn button'));q('#docs .rn button').click();"
            "look('an alternative',q('#flip .seg button:not(.cur)'));look('close the pictures',q('#flip .fh>button'));"
            "look('open: an alternative',q('#flip .seg button:not(.cur)'),act('cur'));flip(null);esc();"
            "type('B');look('a candidate',q('#fdl li:not(.cur)'));look('open: a candidate',q('#fdl li:not(.cur)'),act('cur'));"
            "$('fdin').focus();all.push(getComputedStyle($('fdin')).boxShadow);"
            "out.blue=(all.join(' ').match(/11, 111, 224|0\\.0431373 0\\.435294 0\\.878431/g)||[]).length;$('stat').dataset.pressLooks=JSON.stringify(out);}")
        page = built(with_pages(self.fresh()), "--at", TODAY)          # ?break=1: the row of the checks has buttons
        found = stat(opened(with_added(page, script=steps), "?anim=0&hover=0&break=1"))
        self.assertNotIn("error", found)
        looks = json.loads(found["press-looks"])
        self.maxDiff = None
        bare, fill, black = "none > 8 > 14", "grey > 14 > 20", "black > 84 > 72"
        self.assertEqual(looks, {
            "a count": bare, "the current step": bare, "the legend": bare, "the field that finds": bare, "zoom out": bare,
            "the mark that folds": bare, "the row of the checks": bare, "a row of a list": "other rgb(255, 255, 255) > 8 > 14",
            "an alternative": bare, "a candidate": bare,
            "the finished items": fill, "a folded branch": fill, "close": fill, "switch between them": fill, "close the pictures": fill,
            "the count that waits": "ask12 > ask20 > ask28", "the link to a comparison page": "ask12 > ask20 > ask28",
            "to the alternatives": "ask12 > ask20 > ask28", "the goal": black, "the new diagram": black,
            **{k: black + " / white" for k in ("open: a count", "open: the count that waits", "open: the current step", "open: the legend",
                                                "open: the field that finds", "open: the way around", "open: the row of the checks",
                                                "open: an alternative", "open: a candidate")},
            "blue": 0})
        before = ("<style>.hr .lgbtn.open{background:color-mix(in srgb,#1d1d1f 18%,transparent);color:inherit}"
                  ".hr .find li.cur{background:color-mix(in srgb,var(--hr-doing) 14%,transparent);color:inherit}"
                  ".hr .tools button:hover{background:var(--accent,rgba(118,118,128,.14))}</style>")
        old = json.loads(stat(opened(with_added(page, script=steps, head=before), "?anim=0&hover=0"))["press-looks"])
        self.assertTrue(old["open: the legend"].startswith("other "))
        self.assertTrue(old["open: a candidate"].startswith("other "))
        self.assertEqual((old["zoom out"][:11], old["blue"] > 0), ("none > grey", True))

    def test_the_diagram_turns_dim_only_when_the_pointer_stays_on_a_box(self) -> None:
        """The pointer goes across 6 boxes, 40 ms on each: the diagram does not turn dim. On 1 box it turns dim after 150 ms, in
        120 ms, and off the box bright again after 150 ms. Positive control: with ?hover=0 every box turns it dim and bright again.
        On a computer that is set to less movement the wait is the same, and the dimming has no movement."""
        steps = later(
            "{" + HANDS + "const d=$('stat').dataset, f=()=>root.classList.contains('focus'), turns=[];let last=f();"
            "new MutationObserver(()=>{if(f()!==last){last=f();turns.push(1);}}).observe(root,{attributes:true,attributeFilter:['class']});"
            "const over=k=>box(k).dispatchEvent(new MouseEvent('mouseover',{bubbles:true})),"
            "off=k=>box(k).dispatchEvent(new MouseEvent('mouseout',{bubbles:true,relatedTarget:vp})),"
            "keys=[...boxes.keys()].filter(k=>k.startsWith('item:')).slice(0,6), own=()=>getComputedStyle(root.querySelector('.card:not(.on):not(.self)>.own'));"
            "keys.forEach((k,i)=>{setTimeout(()=>over(k),i*40);setTimeout(()=>off(k),i*40+20);});"
            "setTimeout(()=>{d.across=turns.length;over(keys[0]);d.atStart=String(f());},700);setTimeout(()=>{d.atMid=String(f());},800);"
            "setTimeout(()=>{d.atEnd=String(f());d.fade=own().transitionProperty+' '+own().transitionDuration;off(keys[0]);d.offStart=String(f());},900);"
            "setTimeout(()=>{d.offMid=String(f());},1000);setTimeout(()=>{d.offEnd=String(f());d.turns=turns.length;},1100);}")
        page = with_added(built(self.fresh(), "--at", TODAY), script=steps, head=USUAL_MOVEMENT)
        keys = ("across", "at-start", "at-mid", "at-end", "fade", "off-start", "off-mid", "off-end", "turns")
        found = stat(opened(page))
        self.assertNotIn("error", found)
        self.assertEqual([found[k] for k in keys], ["0", "false", "false", "true", "opacity 0.12s", "true", "true", "false", "2"])
        at_once = stat(opened(page, "?hover=0"))
        self.assertGreaterEqual(int(at_once["across"]), 10)
        self.assertEqual(at_once["at-start"], "true")
        less = stat(opened(with_added(built(self.fresh(), "--at", TODAY), script=steps, head=LESS_MOVEMENT)))
        self.assertEqual([less[k] for k in keys], ["0", "false", "false", "true", "all 0s", "true", "true", "false", "2"])

    def test_the_legend_the_field_and_the_finished_items_close_in_a_short_movement(self) -> None:
        """As the panel does: a copy that takes no room fades away in 140 ms, and is gone after it. The box of the finished items
        is as high again as before they were shown. Negative controls: ?anim=0 and less movement make no copy."""
        steps = later(
            "{const d=$('stat').dataset, a=e=>{if(!e)return 'none';const s=getComputedStyle(e);return [s.animationName,s.animationDuration,s.position].join(' ');};"
            "legend(true);legend(false);d.legend=a(root.querySelector('.foot.ghost'));finder(true);finder(false);d.find=a(root.querySelector('.find.ghost'));"
            "const pb=root.querySelector('.pilebtn'), b=pb.closest('.box'), h0=b.offsetHeight;press(pb);const h1=b.offsetHeight;press(pb);"
            "d.pile=a(root.querySelector('.piled.ghost'));d.pileHigh=String(h1>h0&&b.offsetHeight===h0);"
            "setTimeout(()=>{d.left=root.querySelectorAll('.ghost').length;},400);}")
        page = built(self.fresh(), "--at", TODAY)
        keys = ("legend", "find", "pile", "pile-high", "left")
        found = stat(opened(with_added(page, script=steps, head=USUAL_MOVEMENT), OPEN_ALL))
        self.assertNotIn("error", found)
        self.assertEqual([found[k] for k in keys], ["hr-out-drop 0.14s absolute", "hr-out-drop 0.14s absolute",
                                                    "hr-out-fade 0.14s absolute", "true", "0"])
        for control, head, query in (("?anim=0", USUAL_MOVEMENT, OPEN_ALL + "&anim=0"), ("less movement", LESS_MOVEMENT, OPEN_ALL)):
            still = stat(opened(with_added(page, script=steps, head=head), query))
            self.assertEqual([still[k] for k in keys], ["none", "none", "none", "true", "0"], control)

    def test_the_panel_fades_from_what_it_showed_to_what_it_shows_now(self) -> None:
        """A list that opens comes as before. Another list in the open panel: a copy of the first lies over the panel and fades
        in 80 ms, and the new list comes in the 120 ms after that. Then nothing of it is left. A box that is chosen with a list
        open, and then another box, do the same. Negative control: ?anim=0."""
        steps = later(
            "{" + HANDS + "const d=$('stat').dataset, a=e=>{if(!e)return 'none';const s=getComputedStyle(e);return [s.animationName,s.animationDuration,s.animationDelay].join(' ');},"
            "chip=k=>root.querySelector(`[data-chip='${k}']`).click(), p=$('docs');"
            "chip('ask');d.first=String(!!root.querySelector('.docs.ghost'));chip('running');"
            "d.old=a(root.querySelector('.docs.ghost.swap'));d.now=a(p.firstElementChild);d.over=String(!!p.nextElementSibling&&p.nextElementSibling.classList.contains('swap'));"
            "setTimeout(()=>{d.after=[root.querySelectorAll('.ghost').length,p.className,a(p.firstElementChild)].join('|');"
            "press(box('item:B3'));press(box('item:A5'));d.boxes=String(d.swaps);},400);}")
        page = built(self.fresh(), "--at", TODAY)
        keys = ("first", "old", "now", "over", "after", "boxes")
        found = stat(opened(with_added(page, script=steps, head=USUAL_MOVEMENT)))
        self.assertNotIn("error", found)
        self.assertEqual([found[k] for k in keys], ["false", "hr-out-fade 0.08s 0s", "hr-in-fade 0.12s 0.08s", "true", "0|docs|none 0s 0s", "3"])
        still = stat(opened(with_added(page, script=steps, head=USUAL_MOVEMENT), "?anim=0"))
        self.assertEqual([still[k] for k in keys], ["false", "none", "none 0s 0s", "false", "0|docs|none 0s 0s", "undefined"])

    def test_a_long_md_is_cut_and_its_button_shows_all_of_it_in_every_alternative(self) -> None:
        """An md higher than 320 px is cut there, with a button in its row. The button shows all of it in both alternatives, and
        less again. Negative control: a short md has no button. The md that is past the limit of an alternative together is
        there by its name, with the reason."""
        root = self.fresh()
        lines = "".join(f"- {i} 行目の確かめ: 2 行で出したとき、探していた文まで {i % 7 + 2} 秒\n" for i in range(1, 81))
        write("branchrail/artifacts/D2-1/記録.md", "# 記録\n\n" + lines)(root)
        write("branchrail/artifacts/D2-2/記録.md", "# 記録\n\n" + lines.replace("秒", "秒（色）"))(root)
        write("branchrail/artifacts/D2-1/メモ.md", "- 一つ目\n- 二つ目\n")(root)
        for i in range(1, 5):
            write(f"branchrail/artifacts/D2-1/大{i}.md", "あ" * 2999 + "\n")(root)
        steps = later(
            "{const d=$('stat').dataset, p=$('docs'), row=n=>[...p.querySelectorAll('.cmp .rn')].find(r=>r.firstElementChild.textContent===n),"
            "cells=r=>{const c=[];for(let e=r.nextElementSibling;e&&!e.classList.contains('rn');e=e.nextElementSibling)c.push(e);return c;},"
            "high=r=>cells(r).map(c=>c.classList.contains('mdc')?c.querySelector('.md').offsetHeight:0), btn=r=>r.querySelector('[data-whole]');"
            "const k=row('記録.md'), m=row('メモ.md');d.mdCut=[high(k).join(','),btn(k)?btn(k).textContent:'none',btn(m)?'button':'none',high(m)[0]<320].join('|');"
            "btn(k).click();d.mdWhole=[high(k).every(h=>h>320),btn(k).textContent,cells(k).filter(c=>c.classList.contains('whole')).length].join('|');"
            "btn(k).click();d.mdAgain=[high(k).join(','),btn(k).textContent].join('|');"
            "d.why=[...p.querySelectorAll('.file .why')].map(e=>e.textContent).join('|');}")
        dom = opened(with_added(built(root, "--at", TODAY), script=steps), "?anim=0&click=" + ".fhead[data-ref='i:D2']")
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual([found[k] for k in ("md-cut", "md-whole", "md-again", "long")],
                         ["320,320|すべてを表示|none|true", "true|短くする|2", "320,320|すべてを表示", "4"])
        self.assertEqual(found["why"], "3,000 字。この案の md の合計が 12,000 字を超えるので、ここでは名前だけを表示します")
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_boxes_in_bad_places_are_counted(self) -> None:
        page = built(self.fresh(), "--at", TODAY)
        dom = opened(page, OPEN_ALL + "&break=1")
        found = counts(dom, ("over", "overlap", "frame-overlap", "cross", "cut", "external", "moved"))
        self.assertEqual(found, {"over": 0, "overlap": 1, "frame-overlap": 4, "cross": 3, "cut": 0, "external": 0,
                                 "moved": 2})
        self.assertRegex(dom, r'<div class="stat bad" id="stat"')

    def test_an_arrow_over_a_box_is_counted(self) -> None:
        """The paths go around the boxes, so the first arrow is drawn again here: straight through a box that is not at its ends."""
        through = ("{const e=edges[0],b=[...boxes.values()].find(q=>q.kind==='card'&&!skipper(e)(q));"
                   "e.el.setAttribute('d',`M${b.x-30},${b.y+b.h/2} L${b.x+b.w+30},${b.y+b.h/2}`);checks();}")
        dom = opened(with_added(built(self.fresh(), "--at", TODAY), script=through))
        self.assertEqual(counts(dom, ("over", "overlap", "frame-overlap")), {"over": 1, "overlap": 0, "frame-overlap": 0})

    def test_a_long_path_to_a_frame_is_given_up_when_a_box_is_on_it(self) -> None:
        """The curve from a box to a frame is taken only with no box on it, however long it is.

        A frame, a box 1,840 px below it and 2 boxes of 67 px between them are put beside the diagram, where nothing
        else is. The 2 boxes are where 19 places on the curve do not look (30 to 97 px and 150 to 217 px above the
        lower box; the first 2 of the 19 places are 131 px and 250 px above it). Without the 2 boxes the curve is taken."""
        look = ("{const x=Math.max(...[...boxes.values(),...frames.values()].map(q=>q.x+q.w))+600, low=60+1840;"
                "const at=(k,y,h)=>({key:k,x:x+48,y,w:204,h,fr:ROOT}), e={a:'t:low',b:'frame:t:far',kind:'work',c:'',ids:[]};"
                "frames.set('t:far',{id:'t:far',x,y:0,w:300,h:60});boxes.set('t:low',at('t:low',low,67));"
                "const free=plan(e).d?'curve':'beside';"
                "boxes.set('t:1',at('t:1',low-97,67));boxes.set('t:2',at('t:2',low-217,67));"
                "const way=plan(e).d?'curve':'beside';"
                "['t:low','t:1','t:2'].forEach(k=>boxes.delete(k));frames.delete('t:far');"
                "$('stat').dataset.long=free+','+way;}")
        found = stat(opened(with_added(built(self.fresh(), "--at", TODAY), script=later(look))))
        self.assertNotIn("error", found)
        self.assertEqual(found["long"], "curve,beside")

    def test_a_curve_to_a_frame_is_given_up_when_it_comes_near_the_corner_of_a_box(self) -> None:
        """A curve from a box to a frame is taken only when it stays 3 px away from every other box.

        A frame and a box 240 px below it are put beside the diagram, where nothing else is, and the curve between them is
        drawn. Then a third box is put at every place of the curve (every 1 px of its length, but 10 px from its ends), with
        one of its 4 corners 1.1 px over the curve: the curve then goes more than 1 px inside that box, where the checks count
        an arrow over a box. Positive control: at none of the places the curve is taken (looked at every 8 px between its 2
        ends and 1 px inside the boxes, it was taken at 691 of the 1,432 places). Negative control:
        the same box with its corner 4 px away from the curve, at the places where all of the curve stays 4 px away from it,
        leaves the curve as it is (716 of the 1,432 places)."""
        look = ("{const x=Math.max(...[...boxes.values(),...frames.values()].map(q=>q.x+q.w))+600;"
                "const e={a:'t:low',b:'frame:t:far',kind:'work',c:'',ids:[]}, box=(k,x,y)=>({key:k,x,y,w:204,h:67,fr:ROOT});"
                "frames.set('t:far',{id:'t:far',x,y:0,w:300,h:60});boxes.set('t:low',box('t:low',x+400,300));"
                "const d=plan(e).d, s=document.createElementNS(NS,'path');s.setAttribute('d',d);gE.appendChild(s);"
                "const n=s.getTotalLength(), pts=[];for(let l=0;l<=n;l++){const p=s.getPointAtLength(l);pts.push({x:p.x,y:p.y});}s.remove();"
                "const away=q=>Math.min(...pts.map(p=>Math.max(q.x-p.x,p.x-q.x-q.w,q.y-p.y,p.y-q.y-q.h)));"
                "let over=0,kept=0,near=0,far=0,left=0;"
                "pts.slice(10,-10).forEach(p=>[[1,1],[1,-1],[-1,1],[-1,-1]].forEach(([sx,sy])=>{"
                "const c=box('t:c',sx>0?p.x-1.1:p.x+1.1-204,sy>0?p.y-1.1:p.y+1.1-67);boxes.set('t:c',c);near++;if(plan(e).d)over++;"
                "const f=box('t:c',sx>0?p.x+4:p.x-4-204,sy>0?p.y+4:p.y-4-67);if(away(f)>=4){boxes.set('t:c',f);far++;if(plan(e).d)kept++;else left++;}}));"
                "['t:low','t:c'].forEach(k=>boxes.delete(k));frames.delete('t:far');"
                "$('stat').dataset.corner=[/ C/.test(d)?'curve':'beside',near,over,far,kept,left].join();}")
        found = stat(opened(with_added(built(self.fresh(), "--at", TODAY), script=later(look))))
        self.assertNotIn("error", found)
        shape_, near, over, far, kept, left = found["corner"].split(",")
        self.assertEqual((shape_, int(near) > 1000, over), ("curve", True, "0"), found["corner"])
        self.assertEqual((int(far) > 500, int(kept), left), (True, int(far), "0"), found["corner"])

    def test_names_cut_short_and_loading_from_outside_are_counted(self) -> None:
        """Nothing here is fetched: the link is of a kind that loads nothing, and no element is drawn with the 2 backgrounds."""
        page = with_added(built(self.fresh(), "--at", TODAY),
                          head='<style>.hr .t{white-space:nowrap;overflow:hidden}</style><link rel="help" href="//branchrail.invalid/a">'
                               '<style>.nowhere{background:url("https://branchrail.invalid/c.png")}</style>',
                          body='<i hidden style="background:url(https://branchrail.invalid/b.png)"></i>'
                               '<a hidden href="https://branchrail.invalid/d">a link loads nothing</a>')
        found = counts(opened(page), ("cut", "external", "overlap"))
        self.assertEqual(found, {"cut": 1, "external": 3, "overlap": 0})

    def test_a_text_wider_than_its_box_is_counted(self) -> None:
        """A word of 80 letters is broken to fit its box. Without the rule that breaks it, it is wider than the box."""
        root = self.fresh()
        edit(I + "B1-2.md", "next: 全角と半角をそろえる", "next: " + "x" * 80)(root)
        page = built(root, "--at", TODAY)
        self.assertEqual(counts(opened(page)), dict.fromkeys(MUST_BE_0, 0))
        unbroken = with_added(page, head="<style>.hr .nx{overflow-wrap:normal}</style>")
        self.assertEqual(counts(opened(unbroken), ("cut", "overlap")), {"cut": 1, "overlap": 0})

    def test_what_to_do_next_is_shown_in_3_lines_and_in_full_in_the_details(self) -> None:
        root, long = self.fresh(), "全角と半角をそろえてから、かなの大小もそろえる。" * 8
        edit(I + "B1-2.md", "next: 全角と半角をそろえる", "next: " + long)(root)                 # a box
        edit(I + "B1.md", "next: 表記のゆれを吸収する", "next: " + long)(root)                    # the head of a frame
        lines = ("{const n=(k,s)=>{const e=root.querySelector(s);$('stat').dataset[k]="
                 "Math.round(e.clientHeight/parseFloat(getComputedStyle(e).lineHeight))+(e.scrollHeight>e.clientHeight?'+':'');};"
                 "n('box',\"[data-ref='i:B1-2'] .nxt\");n('head',\".fhead[data-ref='i:B1'] .why\");}")
        dom = opened(with_added(built(root, "--at", TODAY), script=lines), "?click=" + "[data-ref='i:B1-2']")
        found = stat(dom)
        self.assertEqual((found["box"], found["head"]), ("3+", "3+"))
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        self.assertIn(f"<dt>次にすること</dt><dd>{long}</dd>", details(dom))

    def test_a_text_of_the_records_stays_text(self) -> None:
        root = self.fresh()
        edit(I + "B3.md", "title: 2 つの結果を混ぜる", "title: " + NASTY)(root)
        edit(I + "B1.md", "next: 表記のゆれを吸収する", "next: " + NASTY)(root)
        edit(S + "取込03.md", "title: やり直しと古い版の扱い", "title: " + NASTY)(root)
        write("CLAUDE.md", f"# {NASTY}\n- {NASTY}\n{NASTY}\n")(root)
        page = built(root, "--at", TODAY)
        text = html.escape(NASTY, quote=False)
        for query, times in (("?click=" + "[data-ref='i:B3']", 4),         # a box, the head of a frame, a session, the details
                             ("?click=" + "[data-ref='s:取込03']", 4),      # the same 3, and the details of the session
                             ("?click=.goalbox", 6)):                       # the same 3, and a heading, a list and a paragraph
            with self.subTest(query):
                dom = opened(page, query)
                self.assertNotIn("data-ran", dom)
                self.assertNotIn("error", stat(dom))
                self.assertEqual(len(re.findall(r"<script\b", dom)), 2)              # the data and the code of the page
                self.assertEqual(drawn(dom).count("<img"), 0)
                self.assertEqual(dom.count(text), times)
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_a_text_of_the_records_stays_text_in_the_panels_too(self) -> None:
        """The purpose of an alternative, what was decided, and the md of a step: in a table, in code, in a heading."""
        root = self.fresh()
        edit(I + "D2-1.md", "該当の箇所の前後を、2 行で出す。", NASTY)(root)
        edit(I + "A5.md", A5_ASK, A5_ASK + "\n- 2026-11-12T11:00+09:00 取込03 ask | " + NASTY + " | 推奨は同じ"
             "\n- 2026-11-12T11:30+09:00 取込03 doing | " + NASTY)(root)
        edit(I + "A5.md", "status: ask", "status: doing")(root)
        write("branchrail/steps/build.md", f"# {NASTY}\n\n| {NASTY} |\n|---|\n| `{NASTY}` |\n\n```\n{NASTY}\n```\n\n"
                                         f"1. **{NASTY}** [{NASTY}](https://example.com/)\n")(root)
        page = built(root, "--at", TODAY)
        text = html.escape(NASTY, quote=False)
        for query, times, pictures in (("?click=" + ".fhead[data-ref='i:D2']", 1, 2),        # the column of the alternative
                                       ("?click=" + "[data-chip='decided']", 2, 0),           # the decision, and its question
                                       ("?click=" + "[data-ref='i:A5']", 2, 0),               # 2 lines of the history
                                       ("?click=" + ".fhead[data-ref='i:S3']", 6, 0)):        # the 6 places in the md of the step
            with self.subTest(query):
                dom = opened(page, query)
                self.assertNotIn("data-ran", dom)
                self.assertNotIn("error", stat(dom))
                self.assertEqual(len(re.findall(r"<script\b", dom)), 2)
                self.assertEqual((drawn(dom).count("<img"), len(re.findall(r'<img class="shot" data-at="\d+,\d+" src="\.\./artifacts/', drawn(dom)))),
                                 (pictures, pictures))
                self.assertEqual(drawn(dom).count(text), times)
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_a_click_shows_the_details_the_documents_and_the_findings(self) -> None:
        """The details of a box are in the panel on the right, under the name of what the box is. Nothing is beside the box."""
        page = built(self.fresh(), "--at", TODAY)
        title = '><div class="dh"><b>{}</b><button data-close="">閉じる</button></div>' + DETAILS + "<h4>{}</h4>"
        dom = opened(page, "?click=" + "[data-ref='i:A5']")
        self.assertIn(title.format("項目の詳細", "古い版の文書を外す"), side(dom))
        self.assertEqual((stat(dom)["detail"], stat(dom)["room"], 'id="pop"' in dom), ("i:A5", "open", False))
        self.assertIn('<div class="docs" id="docs">', dom)                       # shown, and not wide
        self.assertRegex(canvas(dom), r'<div class="box card s-ask self" data-key="item:A5"')
        self.assertIn("<code>branchrail decide A5 \"決めたこと\"</code>", details(dom))
        self.assertIn('href="../artifacts/A5/', details(dom))
        self.assertIn('<dt>履歴</dt><dd><div>2026-11-12 10:20 取込03 判断待ち<span class="pf">古い版の文書も検索に出すか｜'
                      '推奨は「出さない」。古い版が上位 5 件に入った質問が 200 件のうち 23 件あった</span></div></dd>', details(dom))
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        session = opened(page, "?click=" + "[data-ref='s:運用01']")
        self.assertIn(title.format("セッションの詳細", "運用01 毎晩の実行と失敗の通知"), side(session))
        self.assertIn("<dt>中断の理由</dt><dd>通知先の一覧が届いていない</dd>", details(session))
        self.assertEqual((stat(session)["detail"], stat(session)["guide"]), ("s:運用01", ""))
        goal = opened(page, "?click=.goalbox")                                   # the documents: no details, and no box is chosen
        self.assertEqual((stat(dom)["docs"], stat(goal)["docs"], stat(goal)["detail"], details(goal)), ("0", "3", "", ""))
        findings = opened(page, "?click=" + "[data-chip='findings']")
        self.assertEqual(stat(findings)["findings"], "1")
        self.assertIn("完了なのに、裏付けの行がありません", findings.split('id="docs"')[1].split('id="stat"')[0])
        folded = opened(page, "?fold=B2,E")
        self.assertEqual((stat(folded)["folded"], counts(folded)), ("2", dict.fromkeys(MUST_BE_0, 0)))

    def test_a_box_with_artifacts_says_so_and_its_details_show_a_small_picture(self) -> None:
        page = built(self.fresh(), "--at", TODAY)
        loaded = ("setTimeout(()=>{$('stat').dataset.pics=[...document.querySelectorAll('#docs img.th')]"
                  ".map(i=>i.naturalWidth>0&&i.offsetHeight>0&&i.offsetHeight<=98?1:0).join('');},2500);")
        dom = opened(with_added(page, script=loaded), OPEN_ALL + "&click=" + "[data-ref='i:D2-1']")
        self.assertEqual(drawn(dom).count('<span class="m out">成果物 1</span>'), 3)                   # A5, D2-1 and D2-2
        place = "../artifacts/D2-1/" + quote("結果の画面 2 行.svg")
        self.assertIn(f'<dt>成果物</dt><dd><div><a href="{place}" target="_blank" rel="noopener"><img class="th" src="{place}" alt="">'
                      f'</a><a href="{place}" target="_blank" rel="noopener">D2-1/結果の画面 2 行.svg</a></div></dd>', details(dom))
        self.assertEqual(stat(dom)["pics"], "1")                                 # the picture is loaded, and it is small
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))               # a file beside the page is not from outside
        other = opened(with_added(page, script=loaded), "?click=" + "[data-ref='i:A5']")      # not a picture: a link only
        self.assertIn('<a href="../artifacts/A5/', details(other))
        self.assertEqual((details(other).count("<img"), stat(other)["pics"]), (0, ""))
        none = details(opened(page, "?click=" + "[data-ref='i:D3']"))
        self.assertEqual((none.startswith("<h4>部署と年で絞り込む</h4>"), "成果物" in none), (True, False))

    def test_the_alternatives_of_an_item_are_side_by_side_with_their_artifacts(self) -> None:
        page = built(self.fresh(), "--at", TODAY)
        where = ("setTimeout(()=>{const r=[...document.querySelectorAll('#docs .opt')].map(e=>e.getBoundingClientRect());"
                 "Object.assign($('stat').dataset,{cols:r.map(q=>[q.left,q.top,q.width].map(Math.round).join(',')).join(' '),"
                 "pics:[...document.querySelectorAll('#docs .cmp img.shot')].map(i=>i.naturalWidth>0&&i.offsetWidth>200?1:0).join(''),"
                 "wide:String($('docs').classList.contains('wide')),"
                 "widths:[$('docs').offsetWidth,root.clientWidth].join(',')});},2500);")
        head = ".fhead[data-ref='i:D2']"
        dom = opened(with_added(page, script=where), "?click=" + head)
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual((found["compare"], found["pics"], found["detail"], found["wide"]), ("2", "11", "", "true"))
        (left1, top1, width1), (left2, top2, width2) = [[int(n) for n in col.split(",")] for col in found["cols"].split()]
        self.assertEqual(top1, top2)                                             # in 1 row
        self.assertGreaterEqual(left2, left1 + width1)                           # the second is to the right of the first
        self.assertGreater(min(width1, width2), 550)
        self.assertEqual([int(n) for n in found["widths"].split(",")][0], int(found["widths"].split(",")[1]) - 20)   # as wide as the canvas
        panel = side(dom)
        self.assertIn('<b>案を比べる</b><button data-close="">閉じる</button></div><div class="ps">D2 結果に該当の箇所を出す</div>', panel)
        # first the 2 heads, then the row of the pictures. No name is in both alternatives: the first pictures make the first row
        self.assertRegex(panel, r"(?s)<span>該当の箇所を 2 行で出す</span>.*D2-1・進行中.*該当の箇所の前後を、2 行で出す。.*"
                                r"<span>該当の語に色を付ける</span>.*D2-2・進行中.*</section>"
                                r'<div class="rn"><span>1 枚目</span><button data-at="0,0">重ねて見比べる</button></div>'
                                r'<figure><img class="shot" data-at="0,0" src="[^"]+" alt=""><figcaption><a [^>]+>D2-1/結果の画面 2 行\.svg</a></figcaption></figure>'
                                r'<figure><img class="shot" data-at="0,1" src="[^"]+" alt=""><figcaption><a [^>]+>D2-2/結果の画面 色つき\.svg</a></figcaption></figure>'
                                r'</div><div class="det sub"><h4>結果に該当の箇所を出す</h4>')
        self.assertEqual((panel.count('<section class="opt '), panel.count('<img class="shot" data-at=')), (2, 2))
        self.assertNotIn("ほかのファイル", panel)                                 # all the files are pictures
        self.assertNotIn("branchrail pick", panel)                                 # no question is asked yet
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        # the frame of the alternatives looks different, and says what it is
        self.assertEqual(re.findall(r'<div class="frame [^"]*\bpick\b[^"]*" data-br="([^"]+)"', dom), ["D2"])
        self.assertEqual(drawn(dom).count('<span class="m pick">案を比べて 1 つを選ぶ</span>'), 1)
        # the panel goes with the box: clicked again it closes, and the details of another box take its place, not wide.
        # The button that closes it gives up the box too
        for query, shown in (("?click=" + head + "&click=" + head, ""),
                             ("?click=" + head + "&click=" + "[data-ref='i:D2-1']", "i:D2-1"),
                             ("?click=" + head + "&click=" + ".world", ""),
                             ("?click=" + head + "&click=" + "%23docs [data-close]", ""),
                             ("?click=" + ".fhead[data-ref='i:B1']", "i:B1")):
            with self.subTest(query):
                again = opened(page, query)
                self.assertEqual((stat(again)["compare"], stat(again)["detail"]), ("0", shown))
                self.assertEqual(again.count('<div class="docs" id="docs" hidden="">'), 0 if shown else 1)
                self.assertEqual(again.count('<div class="docs wide" id="docs"'), 0)
                self.assertEqual(chosen(again), [shown] if shown else [])
        # the pictures of the items below an alternative are in its column, and an alternative with no artifact says so
        root = self.fresh()
        write(I + "D2-1-1.md", BELOW)(root)
        write("branchrail/artifacts/D2-1-1/下の項目の図.svg", PICTURE)(root)
        (root / "branchrail" / "artifacts" / "D2-2" / "結果の画面 色つき.svg").unlink()
        panel = side(opened(built(root, "--at", TODAY), OPEN_ALL + "&click=" + head))
        first, second = panel.split('<section class="opt ')[1:3]
        self.assertEqual(re.findall(r'<img class="shot" data-at="(\d+,\d+)"', panel), ["0,0", "1,0"])     # both in the column of D2-1
        self.assertIn("D2-1-1/下の項目の図.svg</a></figcaption>", panel)
        self.assertEqual(panel.count('<div class="none">この案にはありません</div>'), 2)
        self.assertEqual((first.count("成果物はまだありません"), second.split("</section>")[0].count('<p class="ps">成果物はまだありません</p>')), (0, 1))
        # a file that is not a picture is in the last row, under its alternative
        root = self.fresh()
        write("branchrail/artifacts/D2-2/測った値.csv", "a,b\n1,2\n")(root)
        panel = side(opened(built(root, "--at", TODAY), OPEN_ALL + "&click=" + head))
        self.assertRegex(panel, r'<div class="rn"><span>ほかのファイル</span></div><div></div>'
                                r'<div><div class="file"><a [^>]+>D2-2/測った値\.csv</a></div></div></div>')

    def test_the_pictures_of_the_same_name_are_in_1_row(self) -> None:
        """Whatever is above them: the purpose of D2-2 is longer, and its head is higher. A picture that only 1 alternative
        has is in a row of its own, and the other alternative says it has none there."""
        root = self.fresh()
        edit(I + "D2-2.md", "該当の語に色を付けて、1 行で出す。", "該当の語に色を付けて、1 行で出す。" * 8)(root)
        for name in ("D2-1/あ.svg", "D2-1/画面/一覧.svg", "D2-2/画面/一覧.svg"):
            write("branchrail/artifacts/" + name, PICTURE)(root)
        rows = ("setTimeout(()=>{$('stat').dataset.rows=JSON.stringify({names:[...document.querySelectorAll('#docs .rn span')].map(e=>e.textContent),"
                "pics:[...document.querySelectorAll('#docs .cmp img.shot')].map(i=>[i.dataset.at,Math.round(i.getBoundingClientRect().top),"
                "i.nextElementSibling.textContent]),heads:[...document.querySelectorAll('#docs .opt p')].map(e=>Math.round(e.offsetHeight))});},2500);")
        dom = opened(with_added(built(root, "--at", TODAY), script=rows), "?click=" + ".fhead[data-ref='i:D2']")
        found = json.loads(stat(dom)["rows"])
        self.assertEqual(found["names"], ["あ.svg", "画面/一覧.svg", "結果の画面 2 行.svg", "結果の画面 色つき.svg"])
        self.assertEqual([p[0] for p in found["pics"]], ["0,0", "1,0", "1,1", "2,0", "3,1"])
        (_, top1, name1), (_, top2, name2) = [p for p in found["pics"] if p[0].startswith("1,")]
        self.assertEqual((name1, name2, top1), ("D2-1/画面/一覧.svg", "D2-2/画面/一覧.svg", top2))
        self.assertGreater(found["heads"][1], found["heads"][0] + 30)           # the heads above them differ
        self.assertEqual(side(dom).count('<div class="none">この案にはありません</div>'), 3)
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        # an item below D2-1 has a picture of the same name too: it makes a row of its own, under the first
        write(I + "D2-1-1.md", BELOW)(root)
        write("branchrail/artifacts/D2-1-1/画面/一覧.svg", PICTURE)(root)
        panel = side(opened(built(root, "--at", TODAY), OPEN_ALL + "&click=" + ".fhead[data-ref='i:D2']"))
        self.assertEqual(re.findall(r'<div class="rn"><span>([^<]+)</span>', panel),
                         ["あ.svg", "画面/一覧.svg", "結果の画面 2 行.svg", "画面/一覧.svg", "結果の画面 色つき.svg"])
        self.assertEqual(re.findall(r'data-at="(\d+,\d+)" src="\.\./artifacts/(D2-[\d-]+)/', panel),
                         [("0,0", "D2-1"), ("1,0", "D2-1"), ("1,1", "D2-2"), ("2,0", "D2-1"), ("3,0", "D2-1-1"), ("4,1", "D2-2")])

    def test_the_pictures_of_a_row_are_over_each_other_and_switch_in_the_same_place(self) -> None:
        root = self.fresh()
        for name in ("D2-1/あ.svg", "D2-1/画面/一覧.svg", "D2-2/画面/一覧.svg"):
            write("branchrail/artifacts/" + name, PICTURE)(root)
        seen = ("setTimeout(()=>{const f=$('flip'), s=f.querySelector('.stage'), R=root.getBoundingClientRect(), r=s?s.getBoundingClientRect():null;"
                "$('stat').dataset.seen=JSON.stringify({hidden:f.hidden,name:f.hidden?'':f.querySelector('.nm').textContent,"
                "cur:[...f.querySelectorAll('.seg .cur')].map(e=>e.dataset.to),"
                "shown:[...f.querySelectorAll('.stage>*')].map(e=>getComputedStyle(e).visibility==='visible'?(e.getAttribute('src')||'').split('/').pop()||e.textContent:''),"
                "places:new Set([...f.querySelectorAll('.stage>*')].map(e=>{const q=e.getBoundingClientRect();return [q.left,q.top,q.width,q.height].map(Math.round).join(',');})).size,"
                "stage:r?[r.top-R.top,R.bottom-r.bottom,r.width].map(Math.round):[]});},2500);")
        page = with_added(built(root, "--at", TODAY), script=seen)
        head = "?click=" + ".fhead[data-ref='i:D2']"
        picture, row = "&click=" + "%23docs img[data-at='1,1']", "&click=" + ".rn [data-at='1,0']"
        for query, at, name, shown in (
                (picture, "1,1", "画面/一覧.svg（2 / 4）", ["", quote("一覧.svg")]),           # a picture opens on its alternative
                (row, "1,0", "画面/一覧.svg（2 / 4）", [quote("一覧.svg"), ""]),               # the button of a row, on the first
                (row + "&key=ArrowRight", "1,1", None, ["", quote("一覧.svg")]),
                (row + "&key=ArrowRight&key=ArrowRight", "1,0", None, None),                # round and back
                (row + "&key=ArrowLeft", "1,1", None, None),
                (row + "&key=ArrowDown&key=ArrowRight", "2,1", "結果の画面 2 行.svg（3 / 4）", ["", "この案にはありません"]),
                (row + "&key=ArrowUp", "0,0", "あ.svg（1 / 4）", [quote("あ.svg"), ""]),
                (row + "&key=ArrowUp&key=ArrowUp", "3,0", "結果の画面 色つき.svg（4 / 4）", ["この案にはありません", ""]),       # round
                (row + "&click=" + "%23flip .stage", "1,1", None, None),                  # a click on the picture: the next one
                (row + "&click=" + "%23flip .seg [data-to='1']", "1,1", None, None)):
            with self.subTest(query):
                found = stat(opened(page, head + query))
                state = json.loads(found["seen"])
                self.assertEqual((found["flip"], found["compare"], state["hidden"]), (at, "2", False))
                self.assertEqual(state["cur"], [at[-1]])
                if name:
                    self.assertEqual(state["name"], name)
                if shown:
                    self.assertEqual(state["shown"], shown)
                self.assertEqual(state["places"], 1)                                  # all of them in the same place
                top, below, width = state["stage"]
                self.assertGreaterEqual(top, 10)
                self.assertGreaterEqual(below, 10)
                self.assertGreater(width, 1100)                                       # as wide as the canvas
        # Escape closes the pictures, and then the panel. So does the close button, and closing the panel closes both
        for query, flip, compare in ((row + "&key=Escape", "", "2"), (row + "&key=Escape&key=Escape", "", "0"),
                                     (row + "&click=" + "%23flip [data-close]", "", "2"),
                                     (row + "&click=" + "%23docs [data-close]", "", "0")):
            with self.subTest(query):
                found = stat(opened(page, head + query))
                self.assertEqual((found["flip"], found["compare"], json.loads(found["seen"])["hidden"]), (flip, compare, True))

    def test_the_md_files_of_the_same_name_are_side_by_side_with_their_texts(self) -> None:
        """Under the rows of the pictures. A table is a table, and what tries to be HTML or a script stays text. An md that only 1
        alternative has is in a row of its own, and the other alternative says it has none there. A longer md is in the last row,
        by its name only. The demo has no md in its alternatives: its panel is as it was (test_the_alternatives_of_an_item_...)."""
        root = self.fresh()
        write("branchrail/artifacts/D2-1/測った値.md", MEASURED)(root)
        write("branchrail/artifacts/D2-2/測った値.md", MEASURED.replace("0.42", "0.47") + NASTY + "\n")(root)
        write("branchrail/artifacts/D2-1/メモ.md", "- 一つ目\n- 二つ目\n")(root)
        write("branchrail/artifacts/D2-2/長い.md", "あ" * 4001 + "\n")(root)
        write("branchrail/artifacts/D2-2/広い表.md", "|" + " 列 |" * 40 + "\n|" + "---|" * 40 + "\n|" + " 値 |" * 40 + "\n")(root)
        write(I + "D2-1-1.md", BELOW)(root)                                     # an item below an alternative
        write("branchrail/artifacts/D2-1-1/下の表.md", "| 下 |\n|---|\n| 1 |\n")(root)
        where =("setTimeout(()=>{$('stat').dataset.texts=JSON.stringify([...document.querySelectorAll('#docs .mdc')].map(e=>{"
                 "const r=e.getBoundingClientRect(), w=e.querySelector('.tw');return [r.left,r.top,r.width].map(Math.round)"
                 ".concat(e.querySelectorAll('.md table').length,e.scrollWidth>e.clientWidth?1:0,w&&w.scrollWidth>w.clientWidth?1:0,e.querySelector('.md').scrollWidth>e.querySelector('.md').clientWidth?1:0);}));},2500);")
        head = "?click=" + ".fhead[data-ref='i:D2']"
        dom = opened(with_added(built(root, "--at", TODAY), script=where), head)
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertNotIn("data-ran", dom)
        self.assertEqual(len(re.findall(r"<script\b", dom)), 2)
        self.assertEqual(found["compare"], "2")
        panel = side(dom)
        self.assertEqual(re.findall(r'<div class="rn"><span>([^<]+)</span>', panel),
                         ["1 枚目", "メモ.md", "測った値.md", "下の表.md", "広い表.md", "ほかのファイル"])
        self.assertEqual(panel.count("<button data-at="), 1)                     # only the pictures can be seen over each other
        self.assertRegex(panel, r'<div class="rn"><span>メモ\.md</span></div><div class="mdc"><div class="md"><ul><li>一つ目</li><li>二つ目</li></ul>'
                                r'</div><div class="file"><a [^>]+>D2-1/メモ\.md</a></div></div><div class="none">この案にはありません</div>')
        for value, alternative in (("0.42", "D2-1"), ("0.47", "D2-2")):
            self.assertIn('<div class="mdc"><div class="md"><h5>測った値</h5><p>2 行で出す案の値である。</p><div class="tw"><table><thead><tr><th>指標</th>'
                          f'<th>値</th></tr></thead><tbody><tr><td>1 件の時間</td><td>{value} 秒</td></tr><tr><td>画面の高さ</td><td>2 行</td></tr>'
                          f'</tbody></table></div><ul><li>長い文書では、前後の行が切れる</li></ul>', panel)
            self.assertRegex(panel, f'<div class="file"><a [^>]+>{alternative}/測った値\\.md</a></div></div>')
        self.assertEqual(panel.count(html.escape(NASTY, quote=False)), 1)
        self.assertRegex(panel, r'<div class="rn"><span>ほかのファイル</span></div><div></div>'
                                r'<div><div class="file"><a [^>]+>D2-2/長い\.md</a><div class="why">4,002 字。4,000 字を超えるので、ここでは名前だけを表示します</div>'
                                r'</div></div></div>')
        self.assertEqual(found["long"], "0")                                     # every md here is lower than its cell
        memo, first, second, below, wide = json.loads(found["texts"])
        self.assertEqual([cell[3:] for cell in (memo, first, second, below, wide)],
                         [[0, 0, 0, 0], [1, 0, 0, 0], [1, 0, 0, 0], [1, 0, 0, 0], [1, 0, 1, 0]])      # nothing is cut off at the side of a cell
        self.assertEqual(below[0], first[0])                                     # in the column of D2-1
        self.assertEqual(first[1], second[1])                                    # in 1 row
        self.assertGreaterEqual(second[0], first[0] + first[2])                 # the second is to the right of the first
        self.assertGreater(first[1], memo[1])
        self.assertEqual((wide[0], wide[2]), (second[0], second[2]))           # a wide table moves sideways inside its column
        self.assertRegex(panel, r'<div class="rn"><span>広い表\.md</span></div><div class="none">この案にはありません</div><div class="mdc">')
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        # negative control: with the mark of the alternatives wrong, the item opens its details, with no text of an md
        edit(I + "D2.md", "pick: one", "pick: two")(root)
        wrong = opened(built(root, "--at", TODAY), head)
        self.assertEqual((stat(wrong)["compare"], stat(wrong)["detail"], drawn(wrong).count('class="mdc"')), ("0", "i:D2", 0))
        self.assertTrue(details(wrong).startswith("<h4>結果に該当の箇所を出す</h4>"))

    def test_the_details_of_an_alternative_lead_to_all_the_alternatives(self) -> None:
        page = built(self.fresh(), "--at", TODAY)
        alt = OPEN_ALL + "&click=" + "[data-ref='i:D2-1']"
        dom = opened(page, alt)
        self.assertRegex(details(dom), r'^<h4>該当の箇所を 2 行で出す</h4><div class="ps">[^<]*</div>'
                                       r'<button class="tocmp" data-tocmp="D2">2 つの案を並べて比べる</button><dl>')
        side_by_side = opened(page, alt + "&click=" + "[data-tocmp]")
        self.assertEqual((stat(side_by_side)["compare"], stat(side_by_side)["detail"]), ("2", ""))    # the panel shows the alternatives instead
        self.assertRegex(side_by_side, r'<div class="docs wide" id="docs"')
        self.assertEqual(chosen(side_by_side), ["i:D2"])                         # the box of D2 is chosen, and no other
        # not an alternative: no button. Nor in the details of the item itself, under the alternatives
        other = details(opened(page, "?click=" + "[data-ref='i:D3']"))
        self.assertEqual((other[:4], "data-tocmp" in other), ("<h4>", False))
        self.assertNotIn("data-tocmp", drawn(opened(page, "?click=" + ".fhead[data-ref='i:D2']")))
        root = self.fresh()                                                       # the mark of the alternatives is wrong
        edit(I + "D2.md", "pick: one", "pick: two")(root)
        wrong = details(opened(built(root, "--at", TODAY), alt))
        self.assertEqual((wrong[:4], "data-tocmp" in wrong), ("<h4>", False))

    def test_the_details_of_a_box_are_in_the_panel_below_the_counts_and_inside_the_canvas(self) -> None:
        """The panel starts 10 below the counts, and ends 10 above the bottom and 10 left of the right edge of the canvas.
        An item with many artifacts: its details are moved up and down inside the panel. With few, there is nothing to move.
        In a narrow page, the panel is 20 narrower than the canvas."""
        place = ("setTimeout(()=>{const d=$('docs'), p=d.getBoundingClientRect(), R=vp.getBoundingClientRect();"
                 "$('stat').dataset.place=[p.top-R.top,R.bottom-p.bottom,p.left-R.left,R.right-p.right,"
                 "parseFloat(root.style.getPropertyValue('--hr-over')),d.scrollHeight-d.clientHeight].map(Math.round).join(',');},2500);")
        where = lambda dom: [int(n) for n in stat(dom)["place"].split(",")]                                 # noqa: E731
        alt = OPEN_ALL + "&anim=0&click=" + "[data-ref='i:D2-1']"            # without movement: the panel is where it ends
        root = self.fresh()
        for n in range(12):
            write(f"branchrail/artifacts/D2-1/画面 {n:02d}.svg", PICTURE)(root)
        top, below, left, right, over, more = where(opened(with_added(built(root, "--at", TODAY), script=place), alt))
        self.assertGreater(over, 30)                                              # the counts lie over the top of the canvas
        self.assertEqual((top, below, right), (over + 10, 10, 10))
        self.assertGreater(more, 500)
        page = built(self.fresh(), "--at", TODAY)
        top, below, left, right, over, more = where(opened(with_added(page, script=place), alt))
        self.assertEqual((top, below, right, more), (over + 10, 10, 10, 0))
        self.assertEqual(left, 1258 - 400 - 10)                                 # 400 wide, on a page 1,258 wide
        top, below, left, right, over, more = where(opened(with_added(page, script=place, head=NARROW), alt))
        self.assertEqual((top, below, left, right), (over + 10, 10, 10, 10))    # on a page 380 wide

    def test_an_item_whose_mark_of_alternatives_is_wrong_is_an_item_like_the_others(self) -> None:
        """Negative control. The mistake is a finding on the item: the head of its frame says so."""
        root = self.fresh()
        edit(I + "D2.md", "pick: one", "pick: two")(root)
        dom = opened(built(root, "--at", TODAY), "?click=" + ".fhead[data-ref='i:D2']")
        self.assertEqual((stat(dom)["compare"], stat(dom)["detail"]), ("0", "i:D2"))
        self.assertTrue(details(dom).startswith("<h4>結果に該当の箇所を出す</h4>"))
        self.assertIn('<div class="docs" id="docs">', dom)                       # the panel of the details, not wide
        self.assertEqual(re.findall(r'<div class="frame [^"]*\bpick\b[^"]*" data-br="([^"]+)"', dom), [])
        self.assertNotIn('<span class="m pick">', drawn(dom))
        head = re.search(r'<div class="fhead[^"]*" data-ref="i:D2">.*?<div class="bar">', dom, re.S).group(0)
        self.assertIn('<div class="mk"><span class="m warn">警告 1</span></div>', head)
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        root = self.fresh()                                    # marked, with no item below it: there is nothing to compare
        edit(I + "D3.md", "status: todo", "status: todo\npick: one")(root)
        dom = opened(built(root, "--at", TODAY), "?click=" + "[data-ref='i:D3']")
        self.assertEqual((stat(dom)["compare"], stat(dom)["detail"]), ("0", "i:D3"))
        self.assertTrue(details(dom).startswith("<h4>部署と年で絞り込む</h4>"))
        self.assertEqual(drawn(dom).count('<span class="m pick">'), 1)                    # only D2

    def test_a_decision_is_in_the_recent_decisions_and_its_row_leads_to_its_item(self) -> None:
        root = self.fresh()
        by = ["--by", "画面02"]
        self.assertEqual(call(root, "ask", "D2", "どちらの案にするか", "推奨は 2 行。読む量が少ない", "--at", "2026-11-12T12:00+09:00", *by)[0], 0)
        asked = side(opened(built(root, "--at", TODAY), "?click=" + ".fhead[data-ref='i:D2']"))
        self.assertIn('<div class="q">質問: どちらの案にするか<br>推奨は 2 行。読む量が少ない</div><div class="cmp"', asked)
        self.assertIn("<code>branchrail pick D2 \"決めたこと\" --keep &lt;採用する案の ID&gt; --drop &lt;採用しない案の ID&gt;</code>", asked)
        self.assertEqual(asked.count('<div class="q">'), 1)                      # above the alternatives, and not again below
        self.assertEqual(call(root, "pick", "D2", "2 行の案を採る", "--keep", "D2-1", "--drop", "D2-2",
                              "--at", "2026-11-12T12:30+09:00", *by)[0], 0)
        page = built(root, "--at", TODAY)
        chip = "[data-chip='decided']"
        dom = opened(page, "?click=" + chip)
        self.assertEqual(re.findall(r'data-chip="decided"[^>]*>.*?<b>(\d+)</b>', dom), ["1"])
        self.assertEqual(stat(dom)["decided"], "1")
        self.assertIn("この 7 日間に記録された決定（新しい順）。クリックすると、その項目を表示します", side(dom))
        self.assertIn('<li data-go="i:D2"><b>D2 結果に該当の箇所を出す</b><div class="cl">2 行の案を採る</div><span class="pf"><span class="cl">'
                      '質問: どちらの案にするか</span>2026-11-12 12:30 画面02 進行中</span></li>', side(dom))
        went = opened(page, "?click=" + chip + "&click=" + "[data-go]")
        self.assertEqual(stat(went)["went"], "i:D2")
        self.assertRegex(went, r'<div class="fhead self" data-ref="i:D2">')
        # the panel shows the details of the item instead of the list, with a button back to the list
        self.assertEqual((stat(went)["detail"], stat(went)["decided"], stat(went)["compare"]), ("i:D2", "0", "0"))
        self.assertIn('><div class="bk"><button data-back="decided">一覧へ戻る</button></div><div class="dh"><b>枝の詳細</b>', side(went))
        self.assertEqual(counts(went), dict.fromkeys(MUST_BE_0, 0))
        # the alternative that was not chosen stays, with the reason
        chosen = side(opened(page, OPEN_ALL + "&click=" + ".fhead[data-ref='i:D2']"))
        self.assertRegex(chosen, r'(?s)D2-2・中止.*<p><span class="lab">理由</span>2 行の案を採る</p>')
        self.assertNotIn("branchrail pick", chosen)
        late = opened(built(root, "--at", "2026-11-19T12:31+09:00"))             # 7 days and 1 minute later
        self.assertEqual(re.findall(r'data-chip="decided"[^>]*>.*?<b>(\d+)</b>', late), ["0"])

    def test_the_recent_decisions_are_by_day_and_only_the_newest_2_days_are_open(self) -> None:
        """The 7 days stay, but a day older than the newest 2 days that have decisions is 1 folded line."""
        root = self.fresh()
        for item, day in (("C2", "10"), ("E3", "11"), ("B3", "12"), ("D4", "12")):
            self.assertEqual(call(root, "decide", item, "進める", "--asked", "進めるか", "推奨は進める",
                                  "--by", "画面02", "--at", f"2026-11-{day}T10:00+09:00")[0], 0, item)
        side_panel = side(opened(built(root, "--at", TODAY), "?click=[data-chip='decided']"))
        days = re.findall(r'<details data-day="([\d-]+)"( open="")?><summary>([^<]+)</summary>', side_panel)
        self.assertEqual(days, [("2026-11-12", ' open=""', "11-12 の決定 2 件"), ("2026-11-11", ' open=""', "11-11 の決定 1 件"),
                                ("2026-11-10", "", "11-10 の決定 1 件")])
        self.assertEqual(side_panel.count("<li data-go="), 4)          # the folded day keeps its rows
        english = side(opened(built(root, "--at", TODAY, lang="en"), "?click=[data-chip='decided']"))
        self.assertIn("<summary>Decided on 11-10 (1)</summary>", english)

    def test_a_step_shows_its_details_and_how_to_work_in_it_in_1_panel(self) -> None:
        """Under the details of the step, in the same panel. An item that is not a step has its details only (negative control)."""
        page = built(self.fresh(), "--at", TODAY)
        head = ".fhead[data-ref='i:S4']"                      # the step at the right end: its frame would be under the panel
        dom = opened(with_added(page, script=SEEN), "?click=" + head)
        found = stat(dom)
        self.assertEqual((found["guide"], found["detail"], found["room"], found["seen"]), ("S4", "i:S4", "open", "true"))
        self.assertEqual((dom.count('id="pop"'), drawn(dom).count('<div class="dh">')), (0, 1))          # 1 panel, and nothing beside the box
        panel = side(dom)
        self.assertRegex(panel, r'(?s)^[^>]*><div class="dh"><b>ステップの詳細</b><button data-close="">閉じる</button></div>' + DETAILS
                                + r'<h4>修正</h4><div class="ps">S4・未着手・ステップ</div><dl>.*</dl></div>'
                                r'<details open=""><summary>このステップの進め方</summary><div class="ps">steps/4-refine\.ja\.md</div>'
                                r'<div class="md"><h5>ステップ 4: 修正</h5><h6>目的</h6>')
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        build = side(opened(page, "?click=" + ".fhead[data-ref='i:S3']"))
        self.assertIn("<ol><li><code>now</code> が表示した「着手できる項目」から、このセッションで終える 1 つを選ぶ（<code>start</code>）</li>", build)
        for query, shown in (("?click=" + head + "&click=" + head, ""), ("?click=" + head + "&click=" + "[data-ref='i:D2-1']", "i:D2-1")):
            with self.subTest(query):
                again = opened(page, query)
                self.assertEqual((stat(again)["guide"], stat(again)["detail"]), ("", shown))
                self.assertEqual(again.count('<div class="docs" id="docs" hidden="">'), 0 if shown else 1)
                if shown:
                    self.assertEqual((details(again)[:4], side(again).count("このステップの進め方"), side(again).count("<summary>")), ("<h4>", 0, 0))

    def test_a_row_of_a_list_goes_on_to_the_details_and_a_button_goes_back_to_the_list(self) -> None:
        """The panel shows the details of the row instead of the list, and above them a button back to the list. A click on a
        box of the diagram while a list is open does the same, and so does a click on another box after a row.
        Negative controls: a box that is clicked with no list open, or with the documents open, has no such button."""
        page = built(self.fresh(), "--at", TODAY)
        listed, row = "?click=[data-chip='ask']", "&click=[data-go='i:A5']"
        back = lambda dom: re.findall(r'<button data-back="([^"]*)">([^<]*)</button>', side(dom))            # noqa: E731
        dom = opened(page, listed + row)
        found = stat(dom)
        self.assertEqual((found["went"], found["detail"], found["ask"], found["room"]), ("i:A5", "i:A5", "0", "open"))
        self.assertRegex(side(dom), r'^[^>]*><div class="bk"><button data-back="ask">一覧へ戻る</button>' + re.escape(nav(1, 2)) + '</div>'
                                    r'<div class="dh"><b>項目の詳細</b><button data-close="">閉じる</button></div>' + DETAILS
                                    + "<h4>古い版の文書を外す</h4>")
        self.assertEqual((chosen(dom), back(dom), counts(dom)), (["i:A5"], [("ask", "一覧へ戻る")], dict.fromkeys(MUST_BE_0, 0)))
        # each line: whose details the panel shows, its buttons back to a list, the boxes that are chosen, and the name of the panel
        rows = later(
            "{" + HANDS + "const d=$('stat').dataset, p=$('docs'), out={}, chip=k=>root.querySelector(`[data-chip='${k}']`).click(),"
            "row=r=>p.querySelector(`[data-go='${r}']`).click(),"
            "state=()=>[d.detail,p.hidden?'':[...p.querySelectorAll('[data-back]')].map(e=>e.dataset.back+':'+e.textContent).join('+'),"
            "[...root.querySelectorAll('.self')].map(e=>e.dataset.ref).join('+'),p.hidden?'closed':p.querySelector('.dh b').textContent].join(' | ');"
            "const run=(name,f)=>{esc();f();out[name]=state();};"
            "run('a row',()=>{chip('ask');row('i:A5');});"
            "run('back to the list',()=>{chip('ask');row('i:A5');p.querySelector('[data-back]').click();});"
            "run('a session',()=>{chip('running');row('s:取込03');});"
            "run('a box, with a list open',()=>{chip('ask');press(box('item:B3'));});"
            "run('the head of a frame, after a row',()=>{chip('ask');row('i:A5');press(frames.get('B1').head);});"
            "run('a box, with no list open',()=>press(box('item:B3')));"
            "run('a box, with the documents open',()=>{press(box('goal'));press(box('item:B3'));});"
            "run('the details of a row are closed with the button',()=>{chip('ask');row('i:A5');shut();});"
            "run('the details of a row are closed by a click on its box',()=>{chip('ask');row('i:A5');press(box('item:A5'));});"
            "d.rows=JSON.stringify(out);}")
        found = stat(opened(with_added(page, script=rows), "?anim=0"))
        self.assertNotIn("error", found)
        self.assertEqual(json.loads(found["rows"]), {
            "a row": "i:A5 | ask:一覧へ戻る | i:A5 | 項目の詳細", "back to the list": " |  |  | 判断待ち",
            "a session": "s:取込03 | running:一覧へ戻る | s:取込03 | セッションの詳細",
            "a box, with a list open": "i:B3 | ask:一覧へ戻る | i:B3 | 項目の詳細",
            "the head of a frame, after a row": "i:B1 | ask:一覧へ戻る | i:B1 | 枝の詳細",
            "a box, with no list open": "i:B3 |  | i:B3 | 項目の詳細", "a box, with the documents open": "i:B3 |  | i:B3 | 項目の詳細",
            "the details of a row are closed with the button": " |  |  | closed",
            "the details of a row are closed by a click on its box": " |  |  | closed"})

    def test_the_diagram_keeps_its_zoom_and_moves_aside_only_for_a_box_under_the_panel(self) -> None:
        """E3 is on the right of the screen, where the panel opens: the diagram moves to the left by what the right edge of
        the box needs, and the zoom stays. A5 is on the left: nothing moves (negative control). The head of a frame stands
        for its frame. A frame that is wider than the part beside the panel stops with its left edge 8 from the edge of the
        canvas. A box that is clicked while the panel is open comes beside it too. The panel of the alternatives is as wide
        as the canvas: nothing moves. Positive control: without the move, E3 is under the panel."""
        # each line: how far the diagram moved, where the screen is then, what the page says, whether all of the box (of a
        # head: its frame) is on the canvas and left of the panel, and where the page says the screen is. After the bar:
        # where the screen is when the panel has closed, and what the page says
        clicks = later(
            "{" + HANDS + "const d=$('stat').dataset, home={tx,ty,z}, out={}, p=$('docs'),"
            "seen=()=>{const e=root.querySelector('.box.self,.fhead.self'), b=e.classList.contains('fhead')?frames.get(e.parentElement.dataset.br)"
            ":boxes.get(e.dataset.key), right=p.classList.contains('wide')?vp.clientWidth:p.offsetLeft;return b.x*z+tx>=0&&(b.x+b.w)*z+tx<=right;};"
            "const click=(name,...els)=>{esc();({tx,ty,z}=home);view();delete d.aside;els.forEach(e=>press(e));"
            "const open=[d.aside,cam(),d.room,seen(),d.pan].join(' ');shut();out[name]=open+' | '+[cam(),d.room].join(' ');};"
            "click('a box on the right',box('item:E3'));"
            "click('a box on the left',box('item:A5'));"
            "click('the head of a frame',frames.get('S3').head);"
            "click('a box on the right, with the panel open',box('item:A5'),box('item:E3'));"
            "click('the alternatives',frames.get('D2').head);"
            "esc();z=1;const f=frames.get('S3');tx=100-f.x;ty=over()+60-f.y;view();press(f.head);"
            "out['a frame wider than the part beside the panel']=[d.aside,Math.round(f.x*z+tx),Math.round((f.x+f.w)*z+tx)>p.offsetLeft,z].join(' ');"
            "d.clicks=JSON.stringify(out);}")
        page = built(self.fresh(), "--at", TODAY)
        found = stat(opened(with_added(page, script=clicks), "?anim=0", WIDE_SCREEN))
        self.assertNotIn("error", found)
        right = "233 0.409,-209,81 open true -209,81 | 0.409,24,81 back"
        self.maxDiff = None
        self.assertEqual(json.loads(found["clicks"]), {
            "a box on the right": right, "a box on the left": "0 0.409,24,81 open true 24,81 | 0.409,24,81 back",
            "the head of a frame": "256 0.409,-232,81 open true -232,81 | 0.409,24,81 back",
            "a box on the right, with the panel open": right,
            "the alternatives": " 0.409,24,81 wide true 24,81 | 0.409,24,81 ",
            "a frame wider than the part beside the panel": "92 8 true 1"})
        under = json.loads(stat(opened(with_added(page, script="aside=()=>{};" + clicks), "?anim=0", WIDE_SCREEN))["clicks"])
        self.assertEqual(under["a box on the right"], " 0.409,24,81 open false 24,81 | 0.409,24,81 back")

    def test_as_the_panel_closes_the_screen_goes_back_unless_the_user_moved_it(self) -> None:
        """Each line: whether the screen moves as the panel opens, whether it moved after that and before the panel
        closed, what the page says as the panel closes (back, or left where it was), and where the screen is then.
        The user moves the screen with the wheel, with a drag of the canvas, and with the buttons of the zoom and of the
        whole diagram. Negative controls: the wheel over the panel, the button of the way around, a drag of a box, and a
        row of a list (the page moves the screen then, not the user). The button of the whole diagram puts all of the
        diagram beside the panel, and under the alternatives it puts it where it is without a panel."""
        trips = later(
            "{" + HANDS + "const d=$('stat').dataset, home={tx,ty,z}, out={}, chip=()=>root.querySelector(\"[data-chip='ask']\").click();"
            "const trip=(name,open,between,close)=>{esc();({tx,ty,z}=home);view();const start=cam();open();const opened=cam();between();"
            "const moved=cam();(close||shut)();out[name]=[opened===start?'stays':'moves',moved===opened?'still':'moved',d.room,"
            "cam()===start?'as at first':cam()===moved?'as it was left':'elsewhere'].join(', ');};"
            "const right=()=>press(box('item:E3')), nothing=()=>{}, alternatives=()=>press(frames.get('D2').head);"
            "trip('a box on the right',right,nothing);"
            "trip('a box on the left',()=>press(box('item:A5')),nothing);"
            "trip('closed with Escape',right,nothing,esc);"
            "trip('closed by the box again',right,nothing,right);"
            "trip('closed by a click on nothing',right,nothing,()=>press(world));"
            "trip('the wheel',right,()=>wheel({deltaY:90}));"
            "trip('the wheel with Ctrl',right,()=>wheel({deltaY:-200,ctrlKey:true}));"
            "trip('the wheel over the panel',right,()=>wheel({deltaY:90},$('docs')));"
            "trip('a drag of the canvas',right,()=>pull(vp,60,40));"
            "trip('the button that zooms in',right,()=>tool('in').click());"
            "trip('the button of the whole diagram',right,()=>{tool('fit').click();"
            "out.beside=[Math.max(...[...boxes.values(),...frames.values()].map(q=>(q.x+q.w)*z+tx))<=$('docs').offsetLeft,z<home.z].join(' ');});"
            "trip('the button of the way around',right,()=>{tool('around').click();tool('around').click();});"
            "trip('a list',chip,nothing);"
            "trip('a row of a list',chip,()=>$('docs').querySelector(\"[data-go='i:A5']\").click());"
            "trip('the alternatives',alternatives,nothing);"
            "trip('the alternatives and the button of the whole diagram',alternatives,()=>tool('fit').click());"
            "trip('the alternatives from the details',()=>press(box('item:D2-1')),()=>$('docs').querySelector('[data-tocmp]').click());"
            "trip('a drag of a box',right,()=>pull(box('item:B3'),30,20));"
            "d.trips=JSON.stringify(out);}")
        found = stat(opened(with_added(built(self.fresh(), "--at", TODAY), script=trips), "?anim=0"))
        self.assertNotIn("error", found)
        back, left = "moves, still, back, as at first", "moves, moved, left, as it was left"
        self.assertEqual(json.loads(found["trips"]), {
            "a box on the right": back, "a box on the left": "stays, still, back, as at first", "closed with Escape": back,
            "closed by the box again": back, "closed by a click on nothing": back,
            "the wheel": left, "the wheel with Ctrl": left, "the wheel over the panel": back, "a drag of the canvas": left,
            "the button that zooms in": left, "the button of the whole diagram": left, "beside": "true true",
            "the button of the way around": back, "a list": back, "a row of a list": "moves, moved, back, as at first",
            "the alternatives": "stays, still, , as at first",
            "the alternatives and the button of the whole diagram": "stays, still, , as at first",
            "the alternatives from the details": "moves, still, back, as at first", "a drag of a box": back})

    def older_sessions(self, root: Path) -> None:
        """3 sessions before the first one of the branch A, which then has 4: the oldest is not shown at first."""
        for number in (0, 1, 2):
            write(S + f"数える{number}.md", f"---\nid: 数える{number}\ntitle: 集める文書を数える\nstarted: 2026-11-02T1{number}:00+09:00\n"
                                           f"ended: 2026-11-02T1{number}:50+09:00\nclosed: done\nworktree: docsearch\nbranch: main\n---\n"
                                           "文書を数える。\n\n## Handover\n- next: 文書を集める\n")(root)
        edit(I + "A1.md", "## History\n", "## History\n" + "".join(f"- 2026-11-02T1{number}:10+09:00 数える{number} doing\n"
                                                                     for number in (0, 1, 2)))(root)

    def test_a_drag_keeps_the_chosen_box_and_its_panel_and_folding_gives_both_up(self) -> None:
        """Each line: the box that is chosen, the panel, the boxes that are marked as chosen, and whether arrows are bright.
        A drag of the canvas, of a box or of a frame, and a box of items that opens, change none of them: the arrows are
        made again, and are bright again. The mark that folds a frame and the box of the older sessions make the boxes
        again: no box is chosen then, and the panel of the box is closed. A list stays open (negative control)."""
        root = self.fresh()
        self.older_sessions(root)
        kept = later(
            "{" + HANDS + "const d=$('stat').dataset, out={}, fold=()=>press(root.querySelector(\"[data-fold='B2']\")),"
            "state=()=>[String(pinned),String(panelKind),[...root.querySelectorAll('.self')].map(e=>e.dataset.ref).join('+'),"
            "root.querySelectorAll('.edge.on').length>0,$('docs').hidden].join(' ');"
            "press(box('item:A5'));out['a box is chosen']=state();"
            "pull(vp,60,40);out['a drag of the canvas']=state();"
            "pull(box('item:B3'),30,20);out['a drag of another box']=state();"
            "pull(box('item:A5'),30,20);out['a drag of the box itself']=state();"
            "pull(frames.get('A').head,20,10);out['a drag of a frame']=state();"
            "press(box('pile:A').querySelector('.pilebtn'));out['a box of items opens']=state();"
            "fold();out['a frame is folded']=state();"
            "press(frames.get('D2').head);out['the alternatives']=state();"
            "fold();out['a frame is opened, with the alternatives open']=state();"
            "root.querySelector(\"[data-chip='ask']\").click();fold();out['a frame is folded, with a list open']=state();"
            "esc();press(box('item:A5'));press(box('stub:A:0'));out['the older sessions are shown']=state();"
            "press(box('item:A5'));press(box('item:A5'));out['the box is clicked again']=state();"
            "d.kept=JSON.stringify(out);}")
        found = stat(opened(with_added(built(root, "--at", TODAY), script=kept), "?anim=0"))
        self.assertNotIn("error", found)
        there, gone = "i:A5 detail i:A5 true false", "null null  false true"
        self.assertEqual(json.loads(found["kept"]), {
            "a box is chosen": there, "a drag of the canvas": there, "a drag of another box": there, "a drag of the box itself": there,
            "a drag of a frame": there, "a box of items opens": there, "a frame is folded": gone,
            "the alternatives": "i:D2 compare i:D2 true false", "a frame is opened, with the alternatives open": gone,
            "a frame is folded, with a list open": "null ask  false false", "the older sessions are shown": gone,
            "the box is clicked again": gone})

    def test_a_document_shows_tables_code_and_links(self) -> None:
        root = self.fresh()
        write("CLAUDE.md", DOCUMENT)(root)
        dom = opened(built(root, "--at", TODAY), "?click=.goalbox")
        self.assertNotIn("data-ran", dom)
        self.assertEqual(len(re.findall(r"<script\b", dom)), 2)
        panel = side(dom).replace("\r\n", "\n")              # the browser on Windows writes the lines of the code its own way
        for part in ('<h5>決まり</h5>',
                     '<p><b>太字</b>の文と <code>コード **そのまま**</code> と <a href="https://example.com/a?b=1&amp;c=2" '
                     'target="_blank" rel="noopener">外のページ</a> と 中の文書。</p>',
                     '<div class="tw"><table><thead><tr><th>列 A</th><th>列 B</th></tr></thead><tbody>'
                     '<tr><td>a | b</td><td><b>強い</b></td></tr><tr><td>2 行目</td><td>&lt;b&gt;x&lt;/b&gt;</td></tr>'
                     '<tr><td>3 行目</td><td></td></tr></tbody></table></div>',
                     '<pre><code>branchrail now\n  &lt;i&gt;字下げ&lt;/i&gt; | **x**\n- 箇条書きではない</code></pre>',
                     '<ol><li>一つ目</li><li>二つ目<ul><li>中の箇条書き<br>続きの行</li></ul></li></ol><ul><li>別の箇条書き</li></ul>',
                     '<blockquote>引用の文<br>2 行目</blockquote>', '<hr>',
                     '<p>危ない と &lt;script&gt;document.body.dataset.ran=1&lt;/script&gt;</p>'):
            with self.subTest(part):
                self.assertIn(part, panel)
        self.assertEqual([panel.count(mark) for mark in ("```", "|---|", "**強い**", "javascript:")], [0, 0, 0, 0])
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_the_english_page(self) -> None:
        root = self.fresh()
        dom = opened(built(root, "--at", TODAY, lang="en"))
        self.assertNotIn("error", stat(dom))
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        self.assertEqual(re.findall(r'data-chip="(?:decided|drift)"[^>]*><i class="ng"></i><span>([^<]+)</span><b>', dom),
                         ["Recent decisions", "Differences from git"])
        self.assertEqual((drawn(dom).count('<span class="m pick">Choose 1 of these</span>'),
                          drawn(dom).count('<span class="m out">Artifacts 1</span>')), (1, 3))
        compared = opened(built(root, "--at", TODAY, lang="en"), OPEN_ALL + "&click=" + ".fhead[data-ref='i:D2']")
        self.assertIn("<b>Compare the alternatives</b>", side(compared))
        self.assertEqual((stat(compared)["compare"], counts(compared)), ("2", dict.fromkeys(MUST_BE_0, 0)))
        guided = opened(built(root, "--at", TODAY, lang="en"), OPEN_ALL + "&click=" + ".fhead[data-ref='i:S3']")
        self.assertIn('<b>Details of the step</b>', side(guided))
        self.assertIn('<summary>How to work in this step</summary><div class="ps">steps/3-build.md</div><div class="md"><h5>Step 3: Build</h5>',
                      side(guided))
        self.assertEqual(counts(guided), dict.fromkeys(MUST_BE_0, 0))
        row = side(opened(built(root, "--at", TODAY, lang="en"), "?click=[data-chip='ask']&click=[data-go='i:A5']"))
        self.assertIn('><div class="bk"><button data-back="ask">Back to the list</button>' + nav(1, 2, "Previous", "Next")
                      + '</div><div class="dh"><b>Details of the item</b>', row)
        listed = side(opened(built(root, "--at", TODAY, lang="en"), "?click=[data-chip='running']"))
        self.assertIn('<div class="dh"><b>Sessions in progress</b><button data-close="">Close</button></div>'
                      '<div class="ps">Click a row to show its box on the map</div>', listed)
        self.assertIn('<div class="up">In progress, Started 2026-11-12 09:20, Worktree docsearch, Branch main</div>', listed)
        self.assertIn('<html lang="en">', dom)
        self.assertIn("Map made: 2026-11-13 09:00", dom)
        self.assertIn('<button data-act="fit" title="Show all" aria-label="Show all"><svg class="ic-fit"', dom)
        self.assertIn('<button data-act="reset" title="Back to the automatic layout" aria-label="Back to the automatic layout">'
                      '<svg class="ic-reset"', dom)


    def test_back_to_the_automatic_layout_gives_up_what_was_done_by_hand(self) -> None:
        """S1 was opened by hand and B2 folded by hand. The button brings back the frames that fold by themselves."""
        page = built(self.fresh(), "--at", TODAY)
        kept = "<script>localStorage.setItem('branchrail-map:'+location.pathname+':fold','{\"S1\":0,\"B2\":1}')</script>"
        before = stat(opened(with_added(page, script=KEPT, head=kept)))
        self.assertEqual((before["folded-ids"], before["hand"]), ("B2,S2", '{"S1":0,"B2":1}'))
        after = stat(opened(with_added(page, script=KEPT, head=kept), "?click=" + "[data-act='reset']"))
        self.assertEqual((after["folded-ids"], after["hand"]), ("S1,S2", "{}"))

    def test_a_click_on_the_box_of_a_folded_frame_opens_only_that_frame(self) -> None:
        """S1 is finished, so it is 1 box. Opened, it has its 1 session and the box of its finished items.

        It is a step: the 3 other steps are 1 box each beside it, joined by the arrows of their order, and the box of
        the goal is not there. What the limit counts is the 2 boxes inside S1.
        """
        page = with_added(built(self.fresh(), "--at", TODAY), script=KEPT + later(SHAPE))
        inside = "?click=" + ".foldbox[data-key='fold:S1']"
        dom = opened(page, inside)
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual((found["at"], found["hash"], found["folded-ids"], found["hand"]), ("S1", "#S1", "S2,S3,S4", ""))
        self.assertEqual(shape(dom)["frames"], [["S1", 1, ""], ["S2", 1, ""], ["S3", 1, ""], ["S4", 1, ""]])
        self.assertEqual([box[0] for box in shape(dom)["boxes"]], ["ses:準備01", "pile:S1", "fold:S2", "fold:S3", "fold:S4"])
        self.assertEqual(shape(dom)["edges"], [[f"frame:S{n}", f"frame:S{n + 1}", "seq", "step"] for n in (1, 2, 3)])
        self.assertEqual((found["shown"], found["beside"]), ("2", "3"))
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        self.assertNotIn("data-fold=", drawn(dom))            # neither the frame that is open nor the frames beside it have a mark to fold them
        self.assertIn('<div class="crumb" id="crumb"><button data-up="">目的</button> › <b>準備</b></div>', drawn(dom))
        self.assertEqual((found["zoom"], found["world-w"]), ("0.96", "1256"))     # all 4 steps are on a page 1,258 wide
        back = opened(page, inside + "&click=" + ".crumb button[data-up='']")
        self.assertEqual((stat(back)["at"], stat(back)["hash"], stat(back)["folded-ids"]), ("", "", "S1,S2"))
        self.assertIn('<div class="crumb" id="crumb" hidden="">', drawn(back))
        self.assertEqual(counts(back, ("boxes", "frames", "arrows")), {"boxes": 44, "frames": 14, "arrows": 27})

    def test_inside_a_branch_only_the_frame_directly_above_has_the_branches_beside_it(self) -> None:
        """Inside B (under the step S3): the 4 branches beside it are 1 box each, and what the limit counts is the 15 inside B.

        Inside B2 (in B): B1 is beside it. Of the branches of S3, only B is there, as its head. Inside B2-2, 4 deep: the
        3 frames above it are their heads only. An arrow to an item inside a branch that is 1 box ends at the frame of
        that branch: D3 waits for E4, and from inside D that arrow starts at the frame of E.
        """
        page = with_added(built(self.fresh(), "--at", TODAY), script=INSIDE + later(SHAPE))
        for at, above, frames, beside, marks, boxes, shown, arrows in (
                ("B", ["S3"], "S3 A B B1 B2 B2-2 C D E", ["fold:A", "fold:C", "fold:D", "fold:E"], ["B1", "B2", "B2-2"], "17", "15",
                 [["frame:E", "frame:D", "dep"]]),
                ("D", ["S3"], "S3 A B C D D2 E", ["fold:A", "fold:B", "fold:C", "fold:E"], ["D2"], "12", "8", [["frame:E", "item:D3", "dep"]]),
                ("B2", ["S3", "B"], "S3 B B1 B2 B2-2", ["fold:B1"], ["B2-2"], "6", "5", []),
                ("B2-2", ["S3", "B", "B2"], "S3 B B2 B2-2", [], [], "3", "3", []),
                ("A4", ["S3", "A"], "S3 A A4", [], [], "4", "4", [])):               # A has 2 items of its own: they are not there
            with self.subTest(at):
                dom = opened(page, "#" + at)
                found, view = stat(dom), json.loads(stat(dom)["view"])
                self.assertNotIn("error", found)
                self.assertEqual((found["at"], found["boxes"], found["shown"], found["beside"]), (at, boxes, shown, str(len(beside))))
                self.assertEqual((view["up"], view["inUp"], view["beside"], view["marks"]), (above, [], beside, marks))
                self.assertEqual(" ".join(frame[0] for frame in shape(dom)["frames"]), frames)
                self.assertEqual(view["toBeside"], arrows)
                self.assertNotIn("goal", [box[0] for box in shape(dom)["boxes"]])
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_under_a_way_from_the_goal_in_more_lines_the_whole_diagram_is_on_the_screen(self) -> None:
        """In a low window, the height decides the zoom inside B2-2. With a long name, the way from the goal is in 2 lines
        in a narrow window: the diagram is zoomed out by the height of the second line, and ends as far from the bottom
        of the canvas as under a way in 1 line. Negative control: the same page in a wide window, 1 line.
        """
        root = self.fresh()
        edit(I + "B2-2.md", "title: 似た文をすばやく探す",
             "title: 似た文をすばやく探す（近い文の候補を先に絞り、残った候補だけを細かく比べて、順位を付け直す方法を試す）")(root)
        page = with_added(built(root, "--at", TODAY), script=INSIDE)
        narrow, wide = (stat(opened(page, "#B2-2", size)) for size in ((700, 560), (1600, 560)))
        lines, one = json.loads(narrow["view"]), json.loads(wide["view"])
        self.assertNotIn("error", narrow)
        self.assertEqual((one["lines"], one["room"]), (1.4, -2))                 # 1 line: its height is 1.4 times that of a name in it
        self.assertEqual((lines["lines"], lines["room"]), (2.5, one["room"]))    # 2 lines: 25 px higher
        self.assertTrue(0.2 < float(narrow["zoom"]) < float(wide["zoom"]) < 1, (narrow["zoom"], wide["zoom"]))

    def test_the_frame_to_start_from_is_after_the_hash_and_back_goes_to_the_frame_before(self) -> None:
        page = with_added(built(self.fresh(), "--at", TODAY), script=KEPT)
        for query, at in (("#B2", "B2"), ("#B2-2", "B2-2"), ("#S3", "S3"), ("?fold=-#B", "B"),
                          ("#B3", ""), ("#nothing", ""), ("#%E0%A4%A", "")):        # an item, no such frame, not a text
            with self.subTest(query):
                found = stat(opened(page, query))
                self.assertNotIn("error", found)
                self.assertEqual(found["at"], at)
        deep = opened(page, "#B2-2")
        self.assertIn('<button data-up="">目的</button> › <button data-up="S3">実装</button> › <button data-up="B">検索の質</button> › '
                      '<button data-up="B2">意味の近さで探す</button> › <b>似た文をすばやく探す</b></div>', drawn(deep))
        back = with_added(built(self.fresh(), "--at", TODAY), script=KEPT + "setTimeout(()=>history.back(),600);")
        found = stat(opened(back, "?click=" + ".foldbox[data-key='fold:S1']"))
        self.assertEqual((found["at"], found["hash"], found["boxes"]), ("", "", "44"))

    def test_the_places_of_dragged_boxes_are_kept_for_each_frame_to_start_from(self) -> None:
        page = with_added(built(self.fresh(), "--at", TODAY), script=KEPT)
        moved = "?drag=item:A5,40,30"
        inside = moved + "&click=" + ".foldbox[data-key='fold:S1']"
        for query, at, count, keys in ((moved, "", "1", ""), (inside, "S1", "0", ""),
                                       ("?drag=ses:準備01,40,30#S1", "S1", "1", ":at:S1"),
                                       (inside + "&click=" + ".crumb button[data-up='']", "", "1", "")):
            with self.subTest(query):
                found = stat(opened(page, query))
                self.assertNotIn("error", found)
                self.assertEqual((found["at"], found["moved"], found["keys"]), (at, count, keys))

    def test_each_number_above_opens_its_list_in_the_panel(self) -> None:
        """5 numbers that only left boxes bright now open a list too. A number that is 0 opens none (the test of the lists above)."""
        root = self.fresh()
        edit(I + "C2.md", "next:", "next: 保存する質問を 100 件選ぶ")(root)
        page = built(root, "--at", TODAY)
        hint = '<div class="ps">行をクリックすると、図の中のその箱を表示します</div><ul class="fl">'
        for chip, title, rows, parts in (
                ("ask", "判断待ち", 2, (
                    '<li data-go="i:A5"><b>A5 古い版の文書を外す</b><div class="up">実装 › 取り込み</div><div class="q"><span class="cl">質問: 古い版の文書も'
                    '検索に出すか<br>推奨は「出さない」。古い版が上位 5 件に入った質問が 200 件のうち 23 件あった</span></div>'
                    '<span class="pf">2026-11-12 10:20 取込03</span></li>',)),
                ("running", "進行中のセッション", 4, (
                    '<li data-go="s:取込03"><b>取込03 やり直しと古い版の扱い</b><br>途中で落ちたときのやり直しと、古い版の扱いを決める。'
                    '<div class="up">進行中・開始 2026-11-12 09:20・ワークツリー docsearch・ブランチ main</div><div class="up">'
                    '<span class="lab">更新した項目</span>A4 索引を毎晩作り直す<br>A4-2 途中で落ちたらやり直す<br>A5 古い版の文書を外す</div></li>',)),
                ("stalled", "更新のないセッション", 1, (
                    '<li data-go="s:画面02"><b>画面02 該当の箇所を結果に出す</b><br>検索の結果に、該当の箇所を出す。'
                    '<div class="up">4 日間更新なし・開始 2026-11-08 15:40・ワークツリー docsearch・ブランチ main</div>',)),
                ("carried", "未着手のまま持ち越した項目", 3, (
                    '<li data-go="i:B5"><b>B5 社内の略語に対応する</b><div class="up">実装 › 検索の質</div><div class="mk">'
                    '<span class="m carry">持ち越し（検索01 から）</span><span class="m warn">2 回連続で持ち越し</span></div></li>',
                    '<div class="up">実装 › 画面</div><div class="mk"><span class="m carry">持ち越し（画面01 から）</span></div></li>')),
                ("ready", "着手できる項目", 2, (
                    '<li data-go="i:C2"><b>C2 よくある質問の答えを保存しておく</b><div class="up">実装 › 速さ</div>'
                    '<div class="up cl">次にすること: 保存する質問を 100 件選ぶ</div></li>',
                    '<li data-go="i:E3"><b>E3 使われた数を記録する</b><div class="up">実装 › 運用</div></li>'))):
            with self.subTest(chip):
                dom = opened(page, f"?click=[data-chip='{chip}']")
                panel = side(dom)
                self.assertNotIn("error", stat(dom))
                self.assertEqual(stat(dom)[chip], str(rows))
                self.assertIn(f'<div class="dh"><b>{title}</b><button data-close="">閉じる</button></div>' + hint, panel)
                self.assertEqual(panel.count("<li data-go="), rows)
                for part in parts:
                    self.assertIn(part, panel)
                self.assertRegex(dom, rf'<button class="chip c-{chip} act" data-chip="{chip}" ')
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        again = opened(page, "?click=[data-chip='ask']&click=[data-chip='ask']")              # a second click closes the list
        self.assertEqual(stat(again)["ask"], "0")
        self.assertIn('<div class="docs" id="docs" hidden="">', again)
        other = opened(page, "?click=[data-chip='ask']&click=[data-chip='ready']")            # another number: its list replaces it
        self.assertEqual((stat(other)["ask"], stat(other)["ready"]), ("0", "2"))
        edit(S + "取込03.md", "worktree: docsearch\nbranch: main\n", "worktree:\nbranch:\n")(root)     # nothing to say: nothing is said
        bare = side(opened(built(root, "--at", TODAY), "?click=[data-chip='running']"))
        self.assertIn('<div class="up">進行中・開始 2026-11-12 09:20</div>', bare)
        self.assertIn('<div class="up">進行中・開始 2026-11-12 13:10・ワークツリー docsearch・ブランチ main</div>', bare)

    def test_a_row_of_a_list_brings_its_box_to_where_it_can_be_read(self) -> None:
        """Zoomed out below 80%, the diagram comes to 100% at the box. At 80% or more, the zoom stays (negative control)."""
        page = with_added(built(self.fresh(), "--at", TODAY), script=SEEN)
        asked = "&click=[data-chip='ask']"
        stalled = "&click=[data-chip='stalled']&click=[data-go]"                 # 1 box: this number leaves the zoom as it is
        self.assertEqual(stat(opened(page, "?zoom=0.6" + asked))["now"], "0.52")         # a number above is not a row
        for query, went, zoom, box, rows in (
                ("?zoom=0.6" + asked + "&click=[data-go='i:A5']", "i:A5", "1.00", 'card s-ask self" data-key="item:A5"', "ask"),
                ("?zoom=0.79" + asked + "&click=[data-go='i:D5']", "i:D5", "1.00", 'card s-ask self" data-key="item:D5"', "ask"),
                ("?zoom=0.9" + stalled, "s:画面02", "0.90", 'ses stall self" data-key="ses:画面02"', "stalled"),
                ("?zoom=1.4" + stalled, "s:画面02", "1.40", 'ses stall self" data-key="ses:画面02"', "stalled")):
            with self.subTest(query):
                dom = opened(page, query)
                found = stat(dom)
                self.assertNotIn("error", found)
                self.assertEqual((found["went"], found["now"], found["zoom"], found["seen"]), (went, zoom, zoom, "true"))
                self.assertIn('<div class="box ' + box, drawn(dom))
                self.assertEqual((found[rows], found["detail"]), ("0", went))    # the panel stays open: the details of the row, not the list
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        # a frame that is larger than the screen at 100%: its top left corner, where its name is, is on the screen at 100%
        corner = ("setTimeout(()=>{lead('i:S3','decided');const r=frames.get('S3').head.getBoundingClientRect(), v=vp.getBoundingClientRect();"
                  "Object.assign($('stat').dataset,{corner:[r.left-v.left,r.top-v.top-over()].map(Math.round).join(','),now:z.toFixed(2)});},1500);")
        large = stat(opened(with_added(built(self.fresh(), "--at", TODAY), script=corner), "?anim=0"))
        self.assertEqual((large["went"], large["now"], large["corner"]), ("i:S3", "1.00", "24,50"))           # 24 from the left edge, 50 below the counts

    def test_a_row_of_an_item_with_alternatives_opens_them_with_a_button_back_to_the_list(self) -> None:
        root = self.fresh()
        self.assertEqual(call(root, "ask", "D2", "どちらの案にするか", "推奨は 2 行。読む量が少ない", "--at", "2026-11-12T12:00+09:00",
                              "--by", "画面02")[0], 0)
        edit(I + "A5.md", A5_ASK, A5_ASK + "\n- 2026-11-12T12:10+09:00 取込03 ask | 古い版を、いつまで残すか | 推奨は 1 年")(root)   # asked again
        page = built(root, "--at", TODAY)
        listed = "?click=[data-chip='ask']"
        panel = side(opened(page, listed))
        self.assertIn('<div class="q"><span class="cl">質問: 古い版を、いつまで残すか<br>推奨は 1 年</span></div>'
                      '<span class="pf">2026-11-12 12:10 取込03</span></li>', panel)
        self.assertIn('<li data-go="i:D2"><b>D2 結果に該当の箇所を出す</b> <span class="m pick">案を比べて 1 つを選ぶ</span>'
                      '<div class="up">実装 › 画面</div><div class="q"><span class="cl">質問: どちらの案にするか<br>推奨は 2 行。読む量が少ない</span></div>'
                      '<div class="up cl">D2-1 該当の箇所を 2 行で出す<br>D2-2 該当の語に色を付ける</div>'
                      '<span class="pf">2026-11-12 12:00 画面02</span></li>', panel)
        self.assertEqual((panel.count('<span class="m pick">'), panel.count("<li data-go=")), (1, 3))
        dom = opened(page, listed + "&click=[data-go='i:D2']")
        found = stat(dom)
        self.assertEqual((found["went"], found["compare"], found["ask"]), ("i:D2", "2", "0"))
        self.assertIn('><div class="bk"><button data-back="ask">判断待ちの一覧へ戻る</button>' + nav(2, 3) + '</div><div class="dh"><b>案を比べる</b>',
                      side(dom))
        self.assertRegex(dom, r'<div class="docs wide" id="docs"')
        self.assertRegex(dom, r'<div class="fhead self" data-ref="i:D2">')
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        back = opened(page, listed + "&click=[data-go='i:D2']&click=[data-back]")
        self.assertEqual((stat(back)["compare"], stat(back)["ask"]), ("0", "3"))
        self.assertRegex(back, r'<div class="docs" id="docs"')
        self.assertNotIn("data-back", side(back))
        # negative controls: the same panel opened from the box has no such button, and an item without alternatives opens none
        direct = opened(page, "?click=" + ".fhead[data-ref='i:D2']")
        self.assertEqual((stat(direct)["compare"], side(direct).count("data-back")), ("2", 0))
        plain = stat(opened(page, listed + "&click=[data-go='i:A5']"))
        self.assertEqual((plain["went"], plain["compare"], plain["detail"]), ("i:A5", "0", "i:A5"))
        # the same item in another list: its details, as for every other row of that list
        self.assertEqual(call(root, "pick", "D2", "2 行の案を採る", "--keep", "D2-1", "--drop", "D2-2", "--at", "2026-11-12T12:30+09:00",
                              "--by", "画面02")[0], 0)
        other = stat(opened(built(root, "--at", TODAY), "?click=[data-chip='decided']&click=[data-go='i:D2']"))
        self.assertEqual((other["went"], other["compare"], other["detail"]), ("i:D2", "0", "i:D2"))

    def test_what_is_opened_from_a_row_goes_on_to_the_rows_beside_it_and_back_to_its_row(self) -> None:
        """The lists of the counts ask, running, stalled, carried and ready. The details opened from a row have "previous"
        and "next", and where the row is in the list. They open the row before or after, as a click on that row does: D2,
        whose children are alternatives, opens them. The count stays pressed. Back in the list, the boxes of the list are
        bright again, the row is marked, and a pointer over a box leaves all of that as it is. Negative controls: a box
        that is not in the list has no "previous" and "next", a box clicked with no list open leaves no count pressed, and
        the list of the recent decisions is as it was: no "previous" and "next", no count pressed, no row marked."""
        root = self.fresh()
        for argv in (["ask", "D2", "どちらの案にするか", "推奨は 2 行", "--at", "2026-11-12T12:00+09:00", "--by", "画面02"],
                     ["ask", "C2", "どの順に読むか", "推奨は新しい順", "--at", "2026-11-12T12:05+09:00", "--by", "画面02"],
                     ["decide", "C2", "新しい順", "--at", "2026-11-12T12:10+09:00", "--by", "画面02"]):
            self.assertEqual(call(root, *argv)[0], 0, argv)
        page = built(root, "--at", TODAY)
        # each line: the name of the panel, what it shows, its buttons to the rows beside (in brackets: they cannot be
        # pressed), the counts that are pressed, the row that is marked, whether boxes are bright (the boxes of the list,
        # or those related to the box that is chosen), and whether a box is chosen. The sessions in progress are 5: the
        # commands above, run in 画面02, have moved it from the sessions without an update
        steps = later(
            "{" + HANDS + "const d=$('stat').dataset, p=$('docs'), out={}, chip=k=>root.querySelector(`[data-chip='${k}']`).click(),"
            "row=r=>p.querySelector(`[data-go='${r}']`).click(), step=s=>p.querySelector(`[data-step='${s}']`).click(),"
            "back=()=>p.querySelector('[data-back]').click(), nav=()=>{const n=!p.hidden&&p.querySelector('.bk .nav');"
            "return n?[...n.children].map(e=>e.disabled?'('+e.textContent+')':e.textContent).join(' '):'';},"
            "state=()=>[p.hidden?'closed':p.querySelector('.dh b').textContent,inPanel()||'',nav(),"
            "[...root.querySelectorAll('.chip.act')].map(e=>e.dataset.chip).join('+'),[...p.querySelectorAll('li.came')].map(e=>e.dataset.go).join('+'),"
            "root.querySelectorAll('.box.on').length?'bright':'',root.querySelectorAll('.self').length?'chosen':''].join(' | ');"
            "const run=(name,f)=>{esc();f();out[name]=state();};"
            "run('the first row',()=>{chip('ask');row('i:A5');});"
            "run('next',()=>{chip('ask');row('i:A5');step(1);});"
            "run('next twice',()=>{chip('ask');row('i:A5');step(1);step(1);});"
            "run('next twice and previous',()=>{chip('ask');row('i:A5');step(1);step(1);step(-1);});"
            "run('back from the last',()=>{chip('ask');row('i:A5');step(1);step(1);back();});"
            "run('back from the alternatives',()=>{chip('ask');row('i:D5');step(-1);back();});"
            "run('a pointer over a box after back',()=>{chip('ask');row('i:D5');back();"
            "box('item:B3').dispatchEvent(new MouseEvent('mouseover',{bubbles:true}));});"
            "run('a row of the sessions',()=>{chip('running');row('s:検索05');step(1);});"
            "run('a row of the items that are ready',()=>{chip('ready');row('i:C2');step(1);});"
            "run('a box that is not in the list',()=>{chip('ask');press(box('item:B3'));});"
            "run('a box with no list open',()=>press(box('item:B3')));"
            "run('a row of the recent decisions',()=>{chip('decided');row('i:C2');});"
            "run('back to the recent decisions',()=>{chip('decided');row('i:C2');back();});"
            "run('the pressed count',()=>{chip('ask');row('i:A5');chip('ask');});"
            "d.rows=JSON.stringify(out);}")
        found = stat(opened(with_added(page, script=steps), "?anim=0"))
        self.assertNotIn("error", found)
        self.assertEqual(json.loads(found["rows"]), {
            "the first row": "項目の詳細 | i:A5 | (前へ) 1 / 3 次へ | ask |  | bright | chosen",
            "next": "案を比べる | i:D2 | 前へ 2 / 3 次へ | ask |  | bright | chosen",
            "next twice": "項目の詳細 | i:D5 | 前へ 3 / 3 (次へ) | ask |  | bright | chosen",
            "next twice and previous": "案を比べる | i:D2 | 前へ 2 / 3 次へ | ask |  | bright | chosen",
            "back from the last": "判断待ち |  |  | ask | i:D5 | bright | ",
            "back from the alternatives": "判断待ち |  |  | ask | i:D2 | bright | ",
            "a pointer over a box after back": "判断待ち |  |  | ask | i:D5 | bright | ",
            "a row of the sessions": "セッションの詳細 | s:検索04 | 前へ 3 / 5 次へ | running |  | bright | chosen",
            "a row of the items that are ready": "項目の詳細 | i:E3 | 前へ 2 / 2 (次へ) | ready |  | bright | chosen",
            "a box that is not in the list": "項目の詳細 | i:B3 |  | ask |  |  | chosen",
            "a box with no list open": "項目の詳細 | i:B3 |  |  |  |  | chosen",
            "a row of the recent decisions": "項目の詳細 | i:C2 |  |  |  | bright | chosen",
            "back to the recent decisions": "最近の決定 |  |  |  |  |  | ",
            "the pressed count": "closed |  |  |  |  |  | "})

    def test_the_command_is_copied_with_a_button_where_the_page_may_write_to_the_clipboard(self) -> None:
        """The clipboard of the browser is put aside for one that keeps what is written (a browser without a screen copies only
        what a person clicks). Copied: the button says so, and after 1.5 seconds it is as before. Refused: the command is
        selected, for Ctrl+C. Negative controls: the settings of the page do not allow it, or the item has no command: no
        button. In real frames, the page sees whether it may write: not in a sandboxed frame without clipboard-write."""
        page = built(self.fresh(), "--at", TODAY)
        clipboard = ("<script>Object.defineProperty(navigator,'clipboard',{value:{writeText:t=>{document.documentElement.dataset.copied=t;"
                     "return Promise.%s;}}});</script>")
        kept, refused = clipboard % "resolve()", clipboard % "reject(new Error('refused'))"
        not_allowed = ("<script>['featurePolicy','permissionsPolicy'].forEach(k=>Object.defineProperty(document,k,"
                       "{value:{allowsFeature:()=>false}}));</script>")
        press_it = later("{const b=$('docs').querySelector('[data-copy]'), d=$('stat').dataset;d.button=b?b.textContent:'none';"
                         "d.commands=$('docs').querySelectorAll('.cmd code').length;if(!b)return;b.click();"
                         "setTimeout(()=>{d.said=b.textContent;d.picked=String(getSelection());},300);setTimeout(()=>{d.after=b.textContent;},2000);}")
        command = 'branchrail decide A5 "決めたこと"'
        for name, head, item, want in (
                ("copied", kept, "A5", {"button": "コピー", "commands": "1", "said": "コピーしました", "picked": "", "after": "コピー"}),
                ("refused", refused, "A5", {"button": "コピー", "commands": "1", "said": "コピー", "picked": command, "after": "コピー"}),
                ("not allowed", kept + not_allowed, "A5", {"button": "none", "commands": "1"}),
                ("no command", kept, "B3", {"button": "none", "commands": "0"})):
            with self.subTest(name):
                dom = opened(with_added(page, script=press_it, head=head), f"?anim=0&click=[data-ref='i:{item}']")
                found = stat(dom)
                self.assertNotIn("error", found)
                self.assertEqual({k: found.get(k) for k in want}, want)
                self.assertEqual(re.findall(r'<html[^>]* data-copied="([^"]*)"', dom),
                                 [html.escape(command, quote=True)] if want.get("said") or want.get("picked") else [])
        # the page itself, in frames: whether it shows the button is decided as it starts, without a timer (a frame that
        # runs in a process of its own does not move the clock of a browser without a screen)
        added = with_added(page, script="parent.postMessage(Q.get('f')+' '+COPY,'*');")
        wrap = added.with_name("frames.html")
        frames = {"plain": "", "sandboxed": "sandbox='allow-scripts'", "allowed": "sandbox='allow-scripts' allow='clipboard-write'"}
        wrap.write_text("<!doctype html><meta charset='utf-8'><body><div id='out'></div><script>addEventListener('message',"
                        "e=>{const o=document.getElementById('out');o.textContent=[...o.textContent.split('|').filter(Boolean),e.data].sort().join('|');});"
                        "</script>" + "".join(f"<iframe src='{added.name}?anim=0&f={k}' {v} style='width:600px;height:400px'></iframe>"
                                              for k, v in frames.items()), encoding="utf-8", newline="\n")
        said = re.search(r'<div id="out">([^<]*)</div>', opened(wrap, "", (1300, 1400))).group(1)
        self.assertEqual(said, "allowed true|plain true|sandboxed false")

    def test_the_comparison_page_of_a_question_opens_from_the_list_the_details_and_the_alternatives(self) -> None:
        """A5 and D2 wait on the questions of their comparison pages. The link to the page is under the question: in the row
        of the list of the items that wait, in the details of A5, and above the alternatives of D2, once in each. It leads to
        the page of that item, in another tab, and a click on it leaves the panel as it is. After the decision the link is a
        row of the details. Negative controls: D5 waits without a page and B3 has none: no link. A click on a row beside
        its link goes on to the details, as before."""
        root = with_pages(self.fresh())
        page = built(root, "--at", TODAY)
        link = lambda item: (f'<a class="pg" href="../artifacts/{item}/comparison.html" target="_blank" rel="noopener">'    # noqa: E731
                             "比較ページを開く</a>")
        for item in ("A5", "D2"):
            self.assertTrue((page.parent / f"../artifacts/{item}/comparison.html").resolve().is_file())
        panel = side(opened(page, "?click=[data-chip='ask']"))
        rows = dict(re.findall(r'<li data-go="i:([^"]+)">(.*?)</li>', panel))
        self.assertEqual(sorted(rows), ["A5", "D2", "D5"])
        self.assertIn('<div class="q"><span class="cl">質問: 古い版の文書も検索に出すか<br>推奨は「出さない」。古い版が上位 5 件に入った質問が 200 件のうち '
                      "23 件あった</span>" + link("A5") + "</div>", rows["A5"])
        self.assertIn('<div class="q"><span class="cl">質問: 検索の結果に、該当の箇所をどう出すか<br>推奨は案 D2-1</span>' + link("D2") + "</div>",
                      rows["D2"])
        self.assertEqual([rows[item].count('class="pg"') for item in ("A5", "D2", "D5")], [1, 1, 0])
        # each line: the name of the panel, whose details it shows, how many alternatives, and its links with where each is
        steps = later(
            "{" + HANDS + "document.addEventListener('click',e=>{if(e.target.closest('a'))e.preventDefault();},true);"   # no other tab here
            "const d=$('stat').dataset, p=$('docs'), out={}, chip=k=>root.querySelector(`[data-chip='${k}']`).click(),"
            "links=()=>[...p.querySelectorAll('a.pg')].map(a=>a.getAttribute('href')+(a.closest('.q')?' under the question':a.closest('dd')?' in a row':'')),"
            "state=()=>[p.hidden?'closed':p.querySelector('.dh b').textContent,d.detail,d.compare,links().join(' + ')].join(' | ');"
            "const run=(name,f)=>{esc();f();out[name]=state();};"
            "run('the list',()=>chip('ask'));"
            "run('a click on the link of a row',()=>{chip('ask');p.querySelector(`[data-go='i:A5'] a.pg`).click();});"
            "run('a click on the row beside its link',()=>{chip('ask');p.querySelector(`[data-go='i:A5'] .q`).click();});"
            "run('the box of A5',()=>press(box('item:A5')));"
            "run('the head of D2',()=>press(frames.get('D2').head));"
            "run('a click on the link above the alternatives',()=>{press(frames.get('D2').head);p.querySelector('a.pg').click();});"
            "run('a box without a page',()=>press(box('item:B3')));"
            "esc();chip('ask');const a=p.querySelector(`[data-go='i:A5'] a.pg`), ar=a.getBoundingClientRect(), qr=a.closest('.q').getBoundingClientRect(),"
            "text=a.previousElementSibling;"     # in a row, the question and the recommendation are cut after 2 lines
            "d.link=[getComputedStyle(a).display,String(ar.left>=qr.left&&ar.right<=qr.right&&ar.bottom<=qr.bottom+1),"
            "String(text.classList.contains('cl')&&ar.top>=text.getBoundingClientRect().bottom-1),String(ar.height>=22&&ar.width>60)].join();"
            "d.pages=JSON.stringify(out);}")
        found = stat(opened(with_added(page, script=steps), "?anim=0"))
        self.assertNotIn("error", found)
        a5, d2 = "../artifacts/A5/comparison.html under the question", "../artifacts/D2/comparison.html under the question"
        self.assertEqual(json.loads(found["pages"]), {
            "the list": f"判断待ち |  | 0 | {a5} + {d2}",
            "a click on the link of a row": f"判断待ち |  | 0 | {a5} + {d2}",
            "a click on the row beside its link": f"項目の詳細 | i:A5 | 0 | {a5}",
            "the box of A5": f"項目の詳細 | i:A5 | 0 | {a5}",
            "the head of D2": f"案を比べる |  | 2 | {d2}",
            "a click on the link above the alternatives": f"案を比べる |  | 2 | {d2}",
            "a box without a page": "項目の詳細 | i:B3 | 0 | "})
        # the link is on a line of its own under the recommendation, inside the box of the question, and large enough to click
        self.assertEqual(found["link"], "block,true,true,true")
        # after the decisions the link is a row of the details, above the artifacts. A5 is then asked something else: that
        # question has no link, in the details and in the list
        for argv in (["decide", "A5", "出さない", "--at", "2026-11-12T12:30+09:00", "--by", "取込03"],
                     ["ask", "A5", "古い版を、いつまで残すか", "推奨は 1 年", "--at", "2026-11-12T12:35+09:00", "--by", "取込03"],
                     ["pick", "D2", "2 行の案を採る", "--keep", "D2-1", "--drop", "D2-2", "--at", "2026-11-12T12:40+09:00", "--by", "画面02"]):
            self.assertEqual(call(root, *argv)[0], 0, argv)
        page = built(root, "--at", TODAY)
        shown = details(opened(page, "?click=[data-ref='i:A5']"))
        self.assertIn('<div class="q">質問: 古い版を、いつまで残すか<br>推奨は 1 年</div><dl>', shown)
        self.assertIn("<dt>比較ページ</dt><dd>" + link("A5") + "</dd><dt>成果物</dt>", shown)
        self.assertEqual(shown.count('class="pg"'), 1)
        panel = side(opened(page, "?click=.fhead[data-ref='i:D2']"))
        self.assertRegex(panel, r'(?s)<div class="det sub"><h4>結果に該当の箇所を出す</h4>.*<dt>比較ページ</dt><dd>' + re.escape(link("D2"))
                                + "</dd><dt>成果物</dt>")
        self.assertEqual((panel.count('class="pg"'), panel.count('<div class="q">')), (1, 0))
        waiting = side(opened(page, "?click=[data-chip='ask']"))
        self.assertEqual((waiting.count("<li data-go="), waiting.count('class="pg"')), (2, 0))       # A5 and D5: neither waits on a page

    def finding(self) -> Path:
        """The demo, with B2 in the name of A3 and in what to do next on C2, an item whose ID starts with the ID of the
        session 画面02, and a question on E3 that was decided."""
        root = self.fresh()
        edit(I + "A3.md", "title: 画像だけの PDF を読む", "title: 画像だけの PDF を読む（B2 の後に）")(root)
        edit(I + "C2.md", "next:", "next: B2 の索引から、保存する質問を選ぶ")(root)
        write(I + "画面02-1.md", '---\nid: 画面02-1\ntitle: 結果のガイドの文言を直す\nparent: "[[D]]"\nstatus: todo\nafter: []\nnext:\n---\n')(root)
        self.assertEqual(call(root, "decide", "E3", "数は日ごとに数える", "--asked", "使われた数をどう数えるか", "推奨は日ごとに数える",
                              "--by", "画面02", "--at", "2026-11-12T12:00+09:00")[0], 0)
        return built(root, "--at", TODAY)

    def test_the_field_finds_items_and_sessions_by_their_ids_names_and_other_texts(self) -> None:
        """Each line: the candidates, how many were found, and what is said under them. The ID that is what was typed comes
        first, then the IDs that start with it, then the names, then the other texts: B2 lists B2 and the 4 items below it,
        then A3 (its name: after B2-2-2, though its ID comes first), then C2 (what to do next). The session 画面02 comes
        before the item 画面02-1, whose ID starts with it. Full-width letters, half-width ones with their marks, and the
        dashes of a Japanese IME find what the letters of ASCII do. At most 8 are listed. The question, the recommendation and
        what was decided on E3, and the purpose of a session, are found, each under its own name. Negative controls: a text
        that is in no record finds nothing, with nothing typed the field says how it finds, the ID of S1-1 in the history of
        S1 is not a text of S1, and a candidate found by its name has no part of another text under it."""
        steps = later(
            "{" + FINDING + "const d=$('stat').dataset, out={};"
            "['B2','Ｂ２','ｓ４－２','ｓ４ー２','S4','画面02','検索','日ごとに数える','どう数える','推奨は日ごと','途中で落ちたときの',"
            "'ｶﾞｲﾄﾞ','S1-1','zzz',''].forEach(q=>{type(q);out[q]=[listed(),d.findTotal,$('fdl').children.length,$('fds').textContent].join(' | ');});"
            "type('B2');out.names=['i:B2','i:B2-2-1','i:A3'].map(r=>candidate(r).querySelector('.fn span').innerHTML).join(' + ');"
            "out.next=candidate('i:C2').querySelector('.fx').innerHTML;out.noPart=['i:B2','i:A3'].map(r=>!candidate(r).querySelector('.fx')).join();"
            "['日ごとに数える','どう数える','推奨は日ごと','途中で落ちたときの'].forEach(q=>{type(q);"
            "out['in '+q]=[...$('fdl').querySelectorAll('.fx .lab')].map(e=>e.textContent).join(' + ');});"
            "type('200');out.part=candidate('i:A5').querySelector('.fx').innerHTML;"
            "type('画面02');out.session=candidate('s:画面02').querySelector('.fn').firstElementChild.className;"
            "d.found=JSON.stringify(out);}")
        found = stat(opened(with_added(self.finding(), script=steps), "?anim=0"))
        self.assertNotIn("error", found)
        out = json.loads(found["found"])
        b2 = "i:B2 i:B2-1 i:B2-2 i:B2-2-1 i:B2-2-2 i:A3 i:C2 | 7 | 7 | "
        self.assertEqual({k: v for k, v in out.items() if k in ("B2", "Ｂ２", "ｓ４－２", "ｓ４ー２", "S4", "画面02")}, {
            "B2": b2, "Ｂ２": b2, "ｓ４－２": "i:S4-2 | 1 | 1 | ", "ｓ４ー２": "i:S4-2 | 1 | 1 | ", "S4": "i:S4 i:S4-1 i:S4-2 | 3 | 3 | ",
            "画面02": "s:画面02 i:画面02-1 | 2 | 2 | "})
        self.assertEqual((out["ｶﾞｲﾄﾞ"], out["S1-1"]), ("i:画面02-1 | 1 | 1 | ", "i:S1-1 | 1 | 1 | "))
        self.assertEqual(out["検索"], "s:検索01 s:検索02 s:検索03 s:検索04 s:検索05 i:B i:D1 i:S2-1 | 16 | 8 | 16 件のうち 8 件。文字を追加すると絞り込めます")
        # in the other texts the item comes before the session: what to do next on A4, and the purpose of 取込03
        self.assertEqual([out[q] for q in ("日ごとに数える", "どう数える", "推奨は日ごと", "途中で落ちたときの")],
                         ["i:E3 | 1 | 1 | "] * 3 + ["i:A4 s:取込03 | 2 | 2 | "])
        self.assertEqual([out["in " + q] for q in ("日ごとに数える", "どう数える", "推奨は日ごと", "途中で落ちたときの")],
                         ["決めたこと", "質問", "推奨", "次にすること + 目的"])
        self.assertEqual((out["zzz"], out[""]), (" | 0 | 0 | 見つかりません",
                                                 " | 0 | 0 | ID・名前・目的・次にすること・質問・推奨・決めたことから探します。↑ ↓ で選び、Enter で開きます"))
        self.assertEqual(out["names"], "<b><mark>B2</mark></b> 意味の近さで探す + <b><mark>B2</mark>-2-1</b> 候補を粗く絞る"
                                       " + <b>A3</b> 画像だけの PDF を読む（<mark>B2</mark> の後に）")
        self.assertEqual(out["next"], '<span class="lab">次にすること</span><mark>B2</mark> の索引から、保存する質問を選ぶ')
        self.assertEqual(out["noPart"], "true,true")
        # the part of a long text: 12 letters before what was found
        self.assertEqual(out["part"], '<span class="lab">推奨</span>… 5 件に入った質問が <mark>200</mark> 件のうち 23 件あった')
        self.assertEqual(out["session"], "sg sg-open")                 # 画面02 is in progress again: it decided on E3
        # a text of the records stays text among the candidates: a name found by its ID, a name found by what it has, and the
        # part of another text before and after what was found
        root = self.fresh()
        edit(I + "B3.md", "title: 2 つの結果を混ぜる", "title: " + NASTY)(root)
        edit(I + "D2-1.md", "該当の箇所の前後を、2 行で出す。", "前後を出す。" + NASTY)(root)
        quoted = lambda text: json.dumps(text).replace("</", "<\\/")      # noqa: E731   (in the script of the page, </ would end it)
        texts = later("{" + FINDING + "const out={};['B3','onerror'," + quoted("</script>") + "].forEach(q=>{type(q);out[q]=[listed(),"
                      "$('fdl').querySelectorAll('script,img').length,$('fdl').textContent.split(" + quoted(NASTY) + ").length-1].join(' | ');});"
                      "$('stat').dataset.texts=JSON.stringify(out);}")
        dom = opened(with_added(built(root, "--at", TODAY), script=texts), "?anim=0")
        self.assertNotIn("data-ran", dom)
        self.assertEqual(json.loads(stat(dom)["texts"]), {"B3": "i:B3 i:B3-1 i:B3-2 | 0 | 1", "onerror": "i:B3 i:D2-1 | 0 | 1", "</script>": "i:B3 i:D2-1 | 0 | 1"})

    def test_a_candidate_opens_as_a_row_of_a_list_does_without_a_list_to_go_back_to(self) -> None:
        """Each line: whether the field is open, the name of the panel, whose details or alternatives it shows, whether it
        has a button back to a list (or to the rows beside), the boxes that are chosen, the branch that the diagram shows,
        and what is in the field. Enter opens the first candidate, the down key and Enter the second, the up key from the
        first the last one, and a click the one clicked. S1-1 is inside S1, which is folded: the diagram goes into S1. D2,
        whose children are alternatives, opens them. With a list open, the details have no button back to it. The field
        keeps what was typed, and opens again with the candidate that was opened. Negative controls: Enter while an IME
        converts opens nothing, nor does Enter with nothing found, and Escape in the field closes only the field."""
        steps = later(
            "{" + HANDS + FINDING + "const d=$('stat').dataset, p=$('docs'), out={}, chip=k=>root.querySelector(`[data-chip='${k}']`).click(),"
            "state=()=>[d.findOpen==='1'?'open':'closed',p.hidden?'no panel':p.querySelector('.dh b').textContent,inPanel()||'',"
            "p.hidden||!p.querySelector('.bk,.nav')?'':'back',[...root.querySelectorAll('.self')].map(e=>e.dataset.ref).join('+'),VR,$('fdin').value].join(' | ');"
            "const run=(name,f)=>{finder(false);esc();if(VR!==ROOT)go(ROOT);f();out[name]=state();};"
            "run('Enter',()=>{type('B2-2');key('Enter');});"
            "run('down and Enter',()=>{type('S4');key('ArrowDown');key('Enter');});"
            "run('up from the first',()=>{type('S4');key('ArrowUp');key('Enter');});"
            "run('a click',()=>{type('S4');$('fdl').children[1].click();});"
            "run('inside a folded branch',()=>{type('S1-1');key('Enter');});"
            "run('alternatives',()=>{type('D2');key('Enter');});"
            "run('a session',()=>{type('画面02');key('Enter');});"
            "run('with a list open',()=>{chip('ask');type('B3');key('Enter');});"
            "run('while converting',()=>{type('S4');key('Enter',{isComposing:true});});"
            "run('nothing found',()=>{type('zzz');key('Enter');});"
            "run('Escape in the field',()=>{chip('ask');type('S4');key('Escape');});"
            "run('Escape after it',()=>{chip('ask');type('S4');key('Escape');esc();});"
            "run('Escape outside the field',()=>{chip('ask');type('S4');$('fdin').blur();esc();});"
            "finder(false);esc();type('S4');key('ArrowDown');key('Enter');finder(true);"
            "out.again=[$('fdin').value,[...$('fdl').children].map(e=>e.classList.contains('cur')?'['+e.dataset.find+']':e.dataset.find).join(' '),"
            "$('fdin').getAttribute('aria-activedescendant'),String(document.activeElement===$('fdin'))].join(' | ');"
            "d.opens=JSON.stringify(out);}")
        found = stat(opened(with_added(self.finding(), script=steps), "?anim=0"))
        self.assertNotIn("error", found)
        opens = json.loads(found["opens"])
        # opened again after the second candidate of S4: what was typed, the candidates (the chosen one in brackets), and the keys
        self.assertEqual(opens.pop("again"), "S4 | 0 [1] 2 | fdo-1 | true")
        self.assertEqual(opens, {
            "Enter": "closed | 枝の詳細 | i:B2-2 |  | i:B2-2 |  | B2-2",
            "down and Enter": "closed | 項目の詳細 | i:S4-1 |  | i:S4-1 |  | S4",
            "up from the first": "closed | 項目の詳細 | i:S4-2 |  | i:S4-2 |  | S4",
            "a click": "closed | 項目の詳細 | i:S4-1 |  | i:S4-1 |  | S4",
            "inside a folded branch": "closed | 項目の詳細 | i:S1-1 |  | i:S1-1 | S1 | S1-1",
            "alternatives": "closed | 案を比べる | i:D2 |  | i:D2 |  | D2",
            "a session": "closed | セッションの詳細 | s:画面02 |  | s:画面02 |  | 画面02",
            "with a list open": "closed | 項目の詳細 | i:B3 |  | i:B3 |  | B3",
            "while converting": "open | no panel |  |  |  |  | S4",
            "nothing found": "open | no panel |  |  |  |  | zzz",
            "Escape in the field": "closed | 判断待ち |  |  |  |  | S4",
            "Escape after it": "closed | no panel |  |  |  |  | S4",
            "Escape outside the field": "closed | 判断待ち |  |  |  |  | S4"})

    def test_the_key_slash_opens_the_field_and_its_button_opens_and_closes_it(self) -> None:
        """Each line: whether the field is open, whether it has the keys, whether the page took the key / for itself (in a
        field, the letter is typed), and whether the legend is open. The key / opens the field. Negative controls: / typed in
        the field, or in another field of the page, or with Ctrl, does nothing more. The button opens and closes it, a
        press anywhere else closes it, and the field and the legend do not stay open together."""
        other = '<input id="other">'
        steps = later(
            "{" + FINDING + "const d=$('stat').dataset, out={}, i=$('fdin'), fb=$('fdbtn'),"
            "slash=(el,o)=>!el.dispatchEvent(new KeyboardEvent('keydown',{key:'/',bubbles:true,cancelable:true,...o})),"
            "state=taken=>[d.findOpen==='1'?'open':'closed',document.activeElement===i?'keys':'',taken?'taken':'',$('foot').hidden?'':'legend'].join(' | ');"
            "const run=(name,f)=>{finder(false);legend(false);document.activeElement.blur();out[name]=state(f());};"
            "run('/',()=>slash(document.body));"
            "run('/ in the field',()=>{finder(true);return slash(i);});"
            "run('/ in another field',()=>{$('other').focus();return slash($('other'));});"
            "run('Ctrl and /',()=>slash(document.body,{ctrlKey:true}));"
            "run('the button',()=>{fb.click();});"
            "run('the button twice',()=>{fb.click();fb.click();});"
            "run('a press elsewhere',()=>{fb.click();vp.dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}));});"
            "run('/ with the legend open',()=>{$('lgbtn').click();return slash(document.body);});"
            "run('the legend with the field open',()=>{fb.click();$('lgbtn').dispatchEvent(new PointerEvent('pointerdown',{bubbles:true}));$('lgbtn').click();});"
            "out.title=[fb.title,fb.getAttribute('aria-label'),fb.getAttribute('aria-keyshortcuts'),i.placeholder].join(' | ');"
            "d.keys=JSON.stringify(out);}")
        found = stat(opened(with_added(built(self.fresh(), "--at", TODAY), script=steps, body=other), "?anim=0"))
        self.assertNotIn("error", found)
        self.assertEqual(json.loads(found["keys"]), {
            "/": "open | keys | taken | ", "/ in the field": "open | keys |  | ", "/ in another field": "closed |  |  | ",
            "Ctrl and /": "closed |  |  | ", "the button": "open | keys |  | ", "the button twice": "closed |  |  | ",
            "a press elsewhere": "closed |  |  | ", "/ with the legend open": "open | keys | taken | ",
            "the legend with the field open": "closed |  |  | legend",
            "title": "項目とセッションを探す（キー /） | 項目とセッションを探す（キー /） | / | ID・名前・文の一部"})

    def test_the_field_opens_under_the_buttons_and_the_row_above_keeps_its_width(self) -> None:
        """The field lies under the group of the buttons, with its right edge at theirs, and all of it is on the canvas. The
        button is 28 px wide and high. The row of the counts and the buttons is as it is without the button at the widths of
        1,273 and 900 px. Negative control: the page without the button (taken out by the script) fits at the same level."""
        steps = later(
            "{" + FINDING + "const d=$('stat').dataset, f=$('find'), b=$('fdbtn').getBoundingClientRect(), R=root.getBoundingClientRect();"
            "type('検索');const r=f.getBoundingClientRect(), g=$('fdbtn').closest('.grp').getBoundingClientRect();"
            "d.at=[Math.round(r.right-g.right),Math.round(r.top-g.bottom),String(r.left>=R.left+8&&r.bottom<=R.bottom-8),Math.round(b.width),Math.round(b.height)].join();"
            "const level=+d.topFit;$('fdbtn').style.display='none';fitTop();d.without=d.topFit;d.with=level;}")
        page = with_added(built(self.fresh(), "--at", TODAY), script=steps)
        for size, level in ((WIDE_SCREEN, "2"), ((922, 850), "3")):       # 1,273 px: level 2 since the name of the current step
            with self.subTest(size):
                found = stat(opened(page, "?anim=0", size))
                self.assertNotIn("error", found)
                self.assertEqual((found["with"], found["without"]), (level, level))
                self.assertEqual(found["at"], "0,8,true,28,28")

    def test_a_long_text_of_a_row_is_cut_after_2_lines_and_the_link_below_it_stays(self) -> None:
        """In the rows of the lists of the items that wait, of the items that are ready and of the recent decisions. Each
        line: how many lines the text has on the screen, whether more of it is hidden, and for a row with a comparison page,
        whether its link is below the text, inside the row, and the element at its middle. The long ones are cut after 2
        lines, and the link stays: the question of A5, what to do next on C2, the decision on B3, and the 3 alternatives of
        D6. Negative controls: a short text is not cut (the 2 alternatives of D2), and the details of the same item have
        all of the question and the recommendation."""
        root = with_pages(self.fresh())
        long_next = "保存する質問を 100 件選ぶ。選ぶときは、先月の記録で回数の多い順に並べ、同じ答えになる質問は 1 つにまとめ、答えが古くなる質問は外す"
        edit(I + "C2.md", "next:", "next: " + long_next)(root)
        write(I + "D6.md", CHOICE)(root)
        for number in (1, 2, 3):
            write(I + f"D6-{number}.md", OPTION.format(id=f"D6-{number}", time="2026-11-12T10:00+09:00", session="画面02"))(root)
        self.assertEqual(call(root, "ask", "D6", "どの案にするか", "推奨は 1 つ目", "--by", "画面02", "--at", "2026-11-12T11:00+09:00")[0], 0)
        decided = "古い版は出さない。ただし、利用者が版を指定したときだけ出す。指定の仕方は、検索の箱の横に版の一覧を置き、選んだ版だけを探す形にする"
        self.assertEqual(call(root, "decide", "B3", decided, "--asked", "古い版をどう扱うか", "推奨は出さない", "--by", "取込03",
                              "--at", "2026-11-12T12:00+09:00")[0], 0)
        self.assertEqual(call(root, "decide", "D4", "幅 360 px にする", "--asked", "幅をどうするか", "推奨は 360 px", "--by", "画面02",
                              "--at", "2026-11-12T12:05+09:00")[0], 0)
        page = built(root, "--at", TODAY)
        steps = later(
            "{const d=$('stat').dataset, p=$('docs'), out={}, chip=k=>root.querySelector(`[data-chip='${k}']`).click(),"
            "lines=e=>Math.round(e.clientHeight/parseFloat(getComputedStyle(e).lineHeight)),"
            "look=(name,e)=>{const li=e.closest('li'), a=li.querySelector('a.pg'), r=e.getBoundingClientRect();let link='';"
            "if(a){const q=a.getBoundingClientRect(), l=li.getBoundingClientRect(), at=document.elementFromPoint(q.left+q.width/2,q.top+q.height/2);"
            "link=[String(q.top>=r.bottom-1),String(q.bottom<=l.bottom&&q.left>=l.left),at===a?'the link':at?at.tagName:'nothing'].join(' ');}"
            "out[name]=[lines(e),e.scrollHeight>e.clientHeight+1?'cut':'whole',link].join(' | ');};"
            "chip('ask');['A5','D2','D5'].forEach(k=>look('ask '+k,p.querySelector(`[data-go='i:${k}'] .cl`)));"
            "['D2','D6'].forEach(k=>look('alternatives of '+k,p.querySelector(`[data-go='i:${k}'] div.up.cl`)));"
            "chip('ready');look('ready C2',p.querySelector(`[data-go='i:C2'] .cl`));"
            "chip('decided');look('decided B3',p.querySelector(`[data-go='i:B3'] div.cl`));look('decided D4',p.querySelector(`[data-go='i:D4'] div.cl`));"
            "look('question of B3',p.querySelector(`[data-go='i:B3'] .pf .cl`));"
            "root.querySelector(`[data-chip='decided']`).click();press(boxes.get('item:A5').el);"
            "const q=p.querySelector('.q');out.details=[q.querySelectorAll('.cl').length,q.scrollHeight>q.clientHeight+1?'cut':'whole',"
            "q.textContent.includes('200 件のうち 23 件あった')].join(' | ');d.rows=JSON.stringify(out);}")
        found = stat(opened(with_added(page, script=steps), "?anim=0", WIDE_SCREEN))
        self.assertNotIn("error", found)
        self.assertEqual(json.loads(found["rows"]), {
            "ask A5": "2 | cut | true true the link", "ask D2": "2 | whole | true true the link", "ask D5": "2 | cut | ",
            "alternatives of D2": "2 | whole | false true the link", "alternatives of D6": "2 | cut | ",   # the link is above them
            "ready C2": "2 | cut | ", "decided B3": "2 | cut | ", "decided D4": "1 | whole | ", "question of B3": "1 | whole | ",
            "details": "0 | whole | true"})

    def test_the_current_step_is_named_above_the_diagram_and_its_name_opens_its_details(self) -> None:
        """準備 and 設計 are done, and 実装 (S3) is in progress: the row of the counts starts with its name, after the words of
        the current step, and a line parts it from the counts. A click on the name shows the details of the step and how to
        work in it, as a click on the head of its frame does, and the name stays pressed while they are shown. A second
        click closes them. Inside the branch B2 the frame of S3 is only a head, and the name does the same. 2 steps in
        progress are 2 names, in their order, and the English page has its own words. Negative controls: the details of
        another box leave the name as it was, and with every step done there is no name."""
        steps = later(
            "{" + HANDS + "const d=$('stat').dataset, p=$('docs'), out={}, name=()=>$('counts').querySelector('.stepnm'),"
            "state=()=>[p.hidden?'closed':p.querySelector('.dh b').textContent,d.guide||'',"
            "[...root.querySelectorAll('.self')].map(e=>e.dataset.ref).join('+'),"
            "[...root.querySelectorAll('.stepnm.act')].map(e=>e.dataset.nowStep).join('+')].join(' | ');"
            "out.first=$('counts').children[0].outerHTML+$('counts').children[1].outerHTML;"
            "const run=(n,f)=>{esc();if(VR!==ROOT)go(ROOT);f();out[n]=state();};"
            "run('a click',()=>name().click());"
            "run('a second click',()=>{name().click();name().click();});"
            "run('the head of its frame',()=>press(frames.get('S3').head));"
            "run('another box after it',()=>{name().click();press(box('item:B3'));});"
            "run('inside a branch',()=>{go('B2');name().click();});"
            "d.steps=JSON.stringify(out);}")
        found = stat(opened(with_added(built(self.fresh(), "--at", TODAY), script=steps), "?anim=0"))
        self.assertNotIn("error", found)
        out = json.loads(found["steps"])
        self.assertEqual(out.pop("first"), '<span class="steps"><span class="lab">現在のステップ</span><button class="stepnm s-doing" '
                         'data-now-step="S3" title="実装。クリックすると、このステップの詳細と進め方を表示します" aria-label="現在のステップ 実装">'
                         '<i class="g g-doing"></i><span>実装</span></button></span><i class="sep"></i>')
        self.assertEqual(out, {"a click": "ステップの詳細 | S3 | i:S3 | S3", "a second click": "closed |  |  | ",
                               "the head of its frame": "ステップの詳細 | S3 | i:S3 | S3",
                               "another box after it": "項目の詳細 |  | i:B3 | ", "inside a branch": "ステップの詳細 | S3 | i:S3 | S3"})
        names = later("$('stat').dataset.names=[...$('counts').querySelectorAll('.stepnm')].map(e=>e.dataset.nowStep+' '+e.textContent)"
                      ".join('|')+' / '+$('counts').querySelector('.lab,.chip').textContent;")
        done = both(edit(I + "S3.md", "status: doing", "status: done"), edit(I + "S4.md", "status: todo", "status: done"))
        for name, change, lang, want in (("2 steps in progress", edit(I + "S4.md", "status: todo", "status: doing"), "ja",
                                          "S3 実装|S4 修正 / 現在のステップ"),
                                         ("the English page", both(), "en", "S3 実装 / Current step"),
                                         ("every step done", done, "ja", " / 判断待ち2")):
            with self.subTest(name):
                root = self.fresh()
                change(root)
                dom = opened(with_added(built(root, "--at", TODAY, lang=lang), script=names))
                self.assertEqual(stat(dom)["names"], want)
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_the_details_of_a_closed_session_have_its_handover(self) -> None:
        """What to do next and what was found, under why the session was cut short and above the items it updated. 2 lines
        of the same name are 1 row, and a line without a name is under the name of the handover. A text of the records stays
        text. Negative control: a session in progress has written no handover, and has none of these rows."""
        root = self.fresh()
        edit(S + "取込02.md", "- found: 作り直しは", "- next: 2 つ目の次\n- 名前の無い行 " + NASTY + "\n- found: 作り直しは")(root)
        page = built(root, "--at", TODAY)
        rows = lambda dom: re.findall(r"<dt>([^<]+)</dt><dd>(.*?)</dd>", details(dom))            # noqa: E731
        handed = ("次にすること", "分かったこと", "引き継ぎ", "中断の理由")
        for ref, first, want in (
                ("運用01", ["目的", "中断の理由", "次にすること", "分かったこと", "更新した項目"],
                 {"中断の理由": "通知先の一覧が届いていない", "次にすること": "通知先の一覧が届いたら、失敗の通知を入れる",
                  "分かったこと": "毎晩の実行は登録した"}),
                ("取込02", ["目的", "次にすること", "分かったこと", "引き継ぎ", "更新した項目"],
                 {"次にすること": "途中で落ちたときのやり直しを入れる<br>2 つ目の次",
                  "分かったこと": "作り直しは 12 分 03 秒で終わる。表の中の文字を取ることは、探す質問が 200 件のうち 6 件だったので中止にした",
                  "引き継ぎ": html.escape("名前の無い行 " + NASTY, quote=False)}),
                ("取込03", ["目的", "更新した項目"], {})):
            with self.subTest(ref):
                dom = opened(page, f"?anim=0&click=[data-ref='s:{ref}']")
                self.assertNotIn("error", stat(dom))
                self.assertNotIn("data-ran", dom)
                found = rows(dom)
                self.assertEqual([name for name, _ in found][:len(first)], first)
                self.assertEqual({name: text for name, text in found if name in handed}, want)
        english = opened(built(self.fresh(), "--at", TODAY, lang="en"), "?anim=0&click=[data-ref='s:取込01']")
        self.assertEqual([(name, text) for name, text in rows(english) if name.startswith("What")],
                         [("What to do next", "索引を毎晩作り直す"), ("What was found", "集めた文書は 12,480 件。画像だけの PDF は全体の 4% で、後に回した")])

    def test_an_error_in_the_records_comes_first_in_the_row_of_the_counts_and_says_what_to_hand_to_the_ai(self) -> None:
        """2 items name an item that is not there in `after`: 2 errors, and the warning of the demo. The count of the findings
        is the first count, before the items that wait for a decision, as "エラー 2・警告 1", in the colour of a mark. Each row
        of its list has the words to hand to the AI, with the file, and the button that copies them. When the diagram
        cannot be drawn, the words are under what went wrong, also when the texts of the page cannot be read. Negative
        control: the demo has no error, and its count of the findings is the last one, as "警告 1", without the colour."""
        root = self.fresh()
        edit(I + "B3.md", 'after: ["[[B1]]", "[[B2]]"]', 'after: ["[[B1]]", "[[B9]]"]')(root)
        edit(I + "C3.md", "after: []", 'after: ["[[C9]]"]')(root)
        clipboard = ("<script>Object.defineProperty(navigator,'clipboard',{value:{writeText:t=>{document.documentElement.dataset.copied=t;"
                     "return Promise.resolve();}}});</script>")
        look = later("{const d=$('stat').dataset, c=$('counts'), f=c.querySelector('[data-chip=findings]'),"
                     "n=getComputedStyle(f).backgroundColor.match(/[\\d.]+/g).map(Number);"
                     "d.order=[...c.querySelectorAll('.chip')].map(e=>e.dataset.chip).join(' ');d.chip=f.outerHTML;"
                     "d.red=String(n.length>2&&n[0]>3*n[1]&&n[0]>3*n[2]);f.click();d.pressed=getComputedStyle(f).backgroundColor;"
                     "d.rows=JSON.stringify([...$('docs').querySelectorAll('.fl li')].map(li=>[li.querySelector('b').textContent,"
                     "[...li.querySelector('.cmd').childNodes].map(e=>e.nodeType===3?e.textContent:e.nodeName+':'+e.textContent).join(' | ')]).sort());"
                     "const b=$('docs').querySelector('.fl [data-copy]');if(b)b.click();}")
        dom = opened(with_added(built(root, "--at", TODAY), script=look, head=clipboard), "?anim=0")
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual(found["order"], "findings ask running stalled carried ready decided drift")
        self.assertEqual(found["chip"], '<button class="chip c-findings c-error" data-chip="findings" title="エラー 2・警告 1" aria-label="エラー 2・警告 1">'
                         '<i class="ng bad"></i><span>エラー</span><b>2</b><span class="and">・警告</span><b>1</b></button>')
        self.assertEqual((found["red"], found["pressed"]), ("true", "rgb(29, 29, 31)"))     # pressed: as the other counts are
        self.assertEqual(sorted(json.loads(found["rows"])), [
            ["エラー", "BUTTON:コピー | AI に渡す言葉 | CODE:branchrail check のエラー（branchrail/items/B3.md）を修正してください"],
            ["エラー", "BUTTON:コピー | AI に渡す言葉 | CODE:branchrail check のエラー（branchrail/items/C3.md）を修正してください"],
            ["警告", "BUTTON:コピー | AI に渡す言葉 | CODE:branchrail check の警告（branchrail/items/B2-1.md）を確認してください"]])
        self.assertEqual(len(re.findall(r'<html[^>]* data-copied="branchrail check の(?:エラー|警告)（branchrail/items/[^"]+）を(?:修正してください|確認してください)"', dom)), 1)
        english = stat(opened(with_added(built(root, "--at", TODAY, lang="en"), script=look), "?anim=0"))
        self.assertIn('title="Errors 2, warnings 1" aria-label="Errors 2, warnings 1"><i class="ng bad"></i><span>Errors</span><b>2</b>'
                      '<span class="and">, warnings</span><b>1</b>', english["chip"])
        self.assertIn("Words to hand to the AI | CODE:Fix the error of branchrail check in branchrail/items/B3.md", english["rows"])
        demo = stat(opened(with_added(built(self.fresh(), "--at", TODAY), script=look, head=clipboard), "?anim=0"))
        self.assertEqual((demo["order"], demo["red"]), ("ask running stalled carried ready decided drift findings", "false"))
        self.assertEqual(demo["chip"], '<button class="chip c-findings" data-chip="findings" title="警告" aria-label="警告 1"><i class="ng hot"></i>'
                         '<span>警告</span><b>1</b></button>')
        # the diagram cannot be drawn: the data has no list of items, or cannot be read at all (the texts of the page are not there)
        page = built(self.fresh(), "--at", TODAY)
        text = page.read_text(encoding="utf-8")
        for name, old, new, want in (
                ("no list of items", '"items":[', '"items":0,"was":[',
                 "図を描けませんでした: D.items.map is not a function<div class=\"say\">AI に渡す言葉<code>図を描けませんでした（D.items.map is not a function）。"
                 "branchrail check のエラーを修正してから、branchrail build で図を作り直してください</code>"),
                ("the data cannot be read", diagram.SLOT[:-len("</script>")] + "{", diagram.SLOT[:-len("</script>")] + "x{", None)):
            with self.subTest(name):
                self.assertEqual(text.count(old), 1)
                bad = page.with_name("bad.html")
                bad.write_text(text.replace(old, new), encoding="utf-8", newline="\n")
                note = re.search(r'<div class="failed">(.*?)</div></div>', opened(bad)).group(1)
                if want:
                    self.assertEqual(note, want)
                else:
                    self.assertRegex(note, r"^The map could not be drawn: (.+)<div class=\"say\">Words to hand to the AI<code>"
                                           r"The map could not be drawn \(\1\)\. Fix the errors of branchrail check, then make the "
                                           r"map again with branchrail build</code>$")

    def test_what_can_be_pressed_has_the_pointer_of_a_finger_and_changes_under_the_pointer(self) -> None:
        """Every kind of thing that can be pressed, in the counts, the diagram, the panel and the pictures over each other.
        Each has the pointer of a finger, and changes as the pointer comes over it: a rule of the styles, or the boxes
        related to it stay bright. A picture of an alternative has the pointer that enlarges. The goal and the head of a
        frame have the pointer of a finger, and the pointer of moving only once a drag moves them; the canvas has the hand
        that grabs. 2 kinds that the demo does not have (the older sessions, the other branches) are put on the canvas for
        their rules. Positive control: without the rule of a folded branch, it does not change. Negative controls: the time
        of the diagram and the line under the name in the details are not pressed, and do not change."""
        root = with_pages(self.fresh())
        clipboard = ("<script>Object.defineProperty(navigator,'clipboard',{value:{writeText:()=>Promise.resolve()}});</script>")
        steps = later(
            "{" + HANDS + FINDING + HOVER + "const d=$('stat').dataset, q=s=>root.querySelector(s), shown=s=>[...root.querySelectorAll(s)].find(e=>e.offsetParent!==null)||q(s);"
            "world.insertAdjacentHTML('beforeend','<div class=\"box stub\">older</div><div class=\"box morebox\">more</div>');"
            "[['a count','.chip.c-running'],['a count that waits for a decision','.chip.c-ask'],['a count of 0','.chip.zero'],"
            "['the current step','.stepnm'],['the field that finds','#fdbtn'],['the legend','#lgbtn'],['a button of the view','.tools button'],"
            "['the goal','.goalbox'],['an item','.box.card'],['a session','.box.ses'],['the head of a frame','.fhead'],['a row in a box','.kid'],"
            "['the mark that folds','.fold'],['a folded branch','.foldbox'],['the finished items','.pilebtn'],['the older sessions','.box.stub'],"
            "['the other branches','.box.morebox'],['the row of the checks','.stat button']].forEach(([n,s])=>probe(n,shown(s)));"
            "$('fresh').hidden=false;probe('the new diagram',$('fresh'));$('fresh').hidden=true;probe('not pressed: the time',$('built'));"
            "type('B');probe('a candidate',q('#fdl li'));finder(false);"
            "q(`[data-chip='ask']`).click();probe('a row of a list',q('#docs li[data-go]'));probe('the link to a comparison page',q('#docs a.pg'));"
            "probe('close',q('#docs .dh button'));q('#docs [data-go=\"i:A5\"]').click();probe('back to the list',q('#docs .bk [data-back]'));"
            "probe('previous and next',q('#docs .nav button:not(:disabled)'));probe('copy',q('#docs .cp'));"
            "probe('a file',q('#docs .det dd a[href]:not(.pg)'));probe('not pressed: the line under the name',q('#docs .det .ps'));"
            "esc();press(box('item:D2-1'));probe('to the alternatives',q('#docs .tocmp'));const th=q('#docs a img.th');probe('a small picture',th&&th.parentElement,th);"
            "esc();press(frames.get('S3').head);probe('how to work in the step',q('#docs summary'));"
            "esc();press(frames.get('D2').head);probe('a picture of an alternative',q('#docs .shot'));probe('switch between them',q('#docs .rn button'));"
            "q('#docs .rn button').click();probe('an alternative',q('#flip .seg button:not(.cur)'));probe('the pictures',q('#flip .stage'));"
            "probe('close the pictures',q('#flip .fh>button'));flip(null);esc();"
            "q(`[data-chip='findings']`).click();probe('copy the words',q('#docs .fl .cp'));esc();"
            "go('B2');probe('the way from the goal',q('#crumb button'));go(ROOT);"
            "const sh=document.styleSheets[0];for(let i=sh.cssRules.length-1;i>=0;i--)if((sh.cssRules[i].selectorText||'').includes('.foldbox:hover'))sh.deleteRule(i);"
            "rules();probe('a folded branch without its rule',shown('.foldbox'));"
            "const drag=el=>{const r=el.getBoundingClientRect(), x=r.left+12, y=r.top+8, c=()=>getComputedStyle(el).cursor;el.dispatchEvent(ev('pointerdown',x,y));"
            "const a=[c()];vp.dispatchEvent(ev('pointermove',x+2,y));a.push(c());vp.dispatchEvent(ev('pointermove',x+30,y+10));a.push(c()+' '+getComputedStyle(vp).cursor);"
            "vp.dispatchEvent(ev('pointerup',x+30,y+10));a.push(c());return a.join(' / ');};"
            "out['a drag of the goal']=drag(box('goal'));out['a drag of the head of a frame']=drag(frames.get('B').head);"
            "out['a drag of the canvas']=[getComputedStyle(vp).cursor,drag(vp)].join(' / ');d.pressed=JSON.stringify(out);}")
        found = stat(opened(with_added(built(root, "--at", TODAY), script=steps, head=clipboard), "?anim=0&hover=0&break=1"))
        self.assertNotIn("error", found)
        out = json.loads(found["pressed"])
        self.assertEqual({k: v for k, v in out.items() if k.startswith(("not pressed", "a folded branch without", "a drag"))}, {
            "not pressed: the time": "auto same", "not pressed: the line under the name": "auto same",
            "a folded branch without its rule": "pointer same",
            "a drag of the goal": "pointer / pointer / move move / pointer",
            "a drag of the head of a frame": "pointer / pointer / move move / pointer",
            "a drag of the canvas": "grab / grab / grab / grabbing grabbing / grab"})
        pressed = {k: v for k, v in out.items() if not k.startswith(("not pressed", "a folded branch without", "a drag"))}
        related = ("an item", "a session", "the head of a frame", "a row in a box")
        self.assertEqual(pressed, {k: ("zoom-in css" if k == "a picture of an alternative" else "pointer related" if k in related else "pointer css")
                                   for k in pressed})
        self.assertEqual(len(pressed), 37)

    def test_a_row_whose_box_is_not_in_the_diagram_starts_the_diagram_from_its_branch(self) -> None:
        """Inside a frame that is 1 box, beside the branch that the diagram shows, and in a frame above it. Negative control: a box that is there."""
        page = with_added(built(self.fresh(), "--at", TODAY), script=KEPT + SEEN)
        a5, d5 = "?click=[data-chip='ask']&click=[data-go='i:A5']", "?click=[data-chip='ask']&click=[data-go='i:D5']"
        fold = lambda ids: ("<script>localStorage.setItem('branchrail-map:'+location.pathname+':fold','{"            # noqa: E731
                            + ",".join(f'"{i}":1' for i in ids) + "}')</script>")
        for name, head, query, at, key in (
                ("inside a frame folded by hand", fold(["A"]), a5, "A", "item:A5"),
                ("inside a frame in a folded frame", fold(["A", "S3"]), a5, "A", "item:A5"),
                ("inside a branch beside the one that is shown", "", d5 + "#A", "D", "item:D5"),
                ("in a frame above the branch that is shown", "", a5 + "#A4", "A", "item:A5"),
                ("a session in a folded frame", fold(["D"]), "?click=[data-chip='stalled']&click=[data-go]", "D2", "ses:画面02"),
                ("in the diagram that starts from the goal", "", a5, "", "item:A5"),
                ("in the diagram that starts from a step", "", a5 + "#S3", "S3", "item:A5")):
            with self.subTest(name):
                dom = opened(with_added(page, head=head) if head else page, query)
                found = stat(dom)
                self.assertNotIn("error", found)
                self.assertEqual((found["at"], found["hash"], found["seen"]), (at, "#" + at if at else "", "true"))
                self.assertRegex(canvas(dom), rf'<div class="box [^"]*\bself" data-key="{key}"')
                self.assertNotIn("（クリックで折りたたむ）", canvas(dom))               # no box of items was opened
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        deep = canvas(opened(with_added(page, head=fold(["A"])), a5))
        self.assertIn('<div class="crumb" id="crumb"><button data-up="">目的</button> › <button data-up="S3">実装</button> › '
                      '<b>取り込み</b></div>', deep)
        back = with_added(built(self.fresh(), "--at", TODAY), script=KEPT + "setTimeout(()=>history.back(),600);", head=fold(["A"]))
        found = stat(opened(back, a5))                                           # 1 step back in the browser: the diagram before
        self.assertEqual((found["at"], found["hash"], found["boxes"]), ("", "", "37"))
        # a frame: the diagram starts from the frame that it is in, and the head of the frame is chosen
        frame = opened(with_added(page, head=fold(["B"])), "?click=[data-chip='running']&click=[data-go='s:検索05']")
        self.assertEqual((stat(frame)["at"], stat(frame)["seen"]), ("B2-2", "true"))
        inner = stat(opened(with_added(built(self.fresh(), "--at", TODAY), script=KEPT + sooner("lead('i:B2-2','decided');"),
                                       head=fold(["B"]))))
        self.assertEqual((inner["at"], inner["hash"], inner["went"]), ("B2", "#B2", "i:B2-2"))
        # an item that is a row inside the box of another item: the frame that the box is in
        row = opened(with_added(built(self.fresh(), "--at", TODAY), script=KEPT + sooner("lead('i:B3-1','ready');"), head=fold(["B"])))
        self.assertEqual((stat(row)["at"], stat(row)["hash"]), ("B", "#B"))
        self.assertIn('<div class="kid s-todo self" data-ref="i:B3-1">', canvas(row))

    def test_a_row_opens_the_box_of_items_or_the_older_sessions_that_hold_its_box(self) -> None:
        """A finished item is in the box of the finished items of its frame. A session before the last 3 of its frame is not shown."""
        root = self.fresh()
        self.older_sessions(root)
        page = built(root, "--at", TODAY)
        closed = drawn(opened(page))
        self.assertRegex(closed, r'<div class="box stub" data-key="stub:A:0"[^>]*>これより前のセッション 1 件（クリックで表示）</div>')
        self.assertNotIn('data-key="ses:数える0"', closed)
        self.assertIn('<div class="pilebtn" data-lab="完了 2">完了 2（クリックで表示）</div><div class="piled" hidden="">', closed)
        for name, row, there in (
                ("a finished item", "lead('i:A1','decided');",
                 '<div class="pilebtn" data-lab="完了 2">完了 2（クリックで折りたたむ）</div><div class="piled">'
                 '<div class="card mini s-done self" data-ref="i:A1">'),
                ("an older session", "lead('s:数える0','drift');", '<div class="box ses done self" data-key="ses:数える0"')):
            with self.subTest(name):
                dom = opened(with_added(page, script=KEPT + SEEN + sooner(row)))
                found = stat(dom)
                self.assertNotIn("error", found)
                self.assertEqual((found["at"], found["hash"], found["seen"], found["now"]), ("", "", "true", "1.00"))
                self.assertIn(there, drawn(dom))
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        folded = "<script>localStorage.setItem('branchrail-map:'+location.pathname+':fold','{\"A\":1}')</script>"
        dom = opened(with_added(page, script=KEPT + sooner("lead('s:数える0','drift');"), head=folded))     # both: the frame, then the sessions
        self.assertEqual(stat(dom)["at"], "A")
        self.assertIn('<div class="box ses done self" data-key="ses:数える0"', canvas(dom))

    def many_items(self, count: int) -> Path:
        """The demo, and under the step of building a branch R with `count` unfinished items directly in it.

        The last of them is in progress, the one before it waits for a decision, the second waits for the first,
        and the others are ready. 1 more item is done: its box is below the others.
        """
        root = self.fresh()
        text = "---\nid: {}\ntitle: {}\nparent: \"[[{}]]\"\nstatus: {}\nafter: [{}]\nnext:\n---\n{}"
        write(I + "R.md", text.format("R", "直しをまとめる", "S3", "todo", "", ""))(root)
        write(I + "R-0.md", text.format("R-0", "直しの一覧を作る", "R", "done", "", ""))(root)
        history = "\n## History\n- 2026-11-12T09:30+09:00 画面02 doing\n"
        asked = history + "- 2026-11-12T09:40+09:00 画面02 ask | どちらの修正方法にするか | 推奨は 1 つ目。直す所が 3 か所で済む\n"
        for number in range(1, count + 1):
            status = {count: "doing", count - 1: "ask"}.get(number, "todo")
            write(I + f"R-{number}.md", text.format(f"R-{number}", f"直し {number}", "R", status, '"[[R-1]]"' if number == 2 else "",
                                                    {"doing": history, "ask": asked, "todo": ""}[status]))(root)
        return built(root, "--at", TODAY)

    def test_of_many_unfinished_items_in_a_frame_14_are_shown_and_the_others_are_1_box(self) -> None:
        """16 items: the one that waits for a decision, the one in progress and the first 12 that are ready are shown.

        The others are the item that waits for another item, and the last one that is ready. 15 items: all are shown.
        The 16 boxes go on in lines. In 1 column (?wrap=0), the arrow to the item that waits ends at the box that holds it.
        In lines, an arrow between 2 of the boxes is not drawn, and the arrow of the session ends at the dotted line.
        """
        page = with_added(self.many_items(16), script=SHAPE)
        dom, flat = opened(page, OPEN_ALL), opened(page, OPEN_ALL + "&wrap=0")
        found = stat(dom)
        self.assertNotIn("error", found)
        in_r = [box[0] for box in shape(dom)["boxes"] if box[2] == "R"]
        self.assertEqual(in_r, [f"item:R-{number}" for number in (1, *range(3, 14), 15, 16)] + ["rest:R", "pile:R"])
        self.assertEqual(found["rest"], "2")
        self.assertIn('<div class="pilebtn" data-lab="ほか 2 件の項目">ほか 2 件の項目（クリックで表示）</div><div class="piled" hidden="">'
                      '<div class="card mini s-todo" data-ref="i:R-2">', drawn(dom))
        self.assertEqual([box[0] for box in shape(flat)["boxes"] if box[2] == "R"], in_r)
        self.assertIn(["item:R-1", "rest:R", "dep", ""], shape(flat)["edges"])         # the arrow to R-2 ends at the box that holds it
        self.assertEqual([edge for edge in shape(flat)["edges"] if edge[0] == "ses:画面02" and edge[1].endswith(("R-15", "R-16"))],
                         [["ses:画面02", "item:R-15", "work", ""], ["ses:画面02", "item:R-16", "work", ""]])
        of_r = lambda end: end.startswith(("item:R-", "rest:R", "pile:R", "around:R"))                   # noqa: E731
        self.assertEqual([edge for edge in shape(dom)["edges"] if of_r(edge[0]) or of_r(edge[1])], [["ses:画面02", "around:R:col", "work", ""]])
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        self.assertEqual(counts(flat), dict.fromkeys(MUST_BE_0, 0))
        open_it = "&click=" + ".box[data-key='rest:R'] .pilebtn"
        shown = opened(page, OPEN_ALL + open_it)
        self.assertIn('<div class="pilebtn" data-lab="ほか 2 件の項目">ほか 2 件の項目（クリックで折りたたむ）</div><div class="piled">',
                      drawn(shown))
        self.assertEqual(counts(shown), dict.fromkeys(MUST_BE_0, 0))
        self.assertEqual(counts(opened(page, OPEN_ALL + "&wrap=0" + open_it)), dict.fromkeys(MUST_BE_0, 0))     # in 1 column, the box below it makes room for it
        again = opened(page, OPEN_ALL + open_it + "&click=" + "[data-fold='B']")        # it stays shown when the boxes are made again
        self.assertIn('（クリックで折りたたむ）</div><div class="piled"><div class="card mini s-todo" data-ref="i:R-2">', drawn(again))
        led = opened(with_added(self.many_items(16), script=sooner("lead('i:R-2','ready');")))      # a row of a list about R-2 opens it too
        self.assertIn('<div class="pilebtn" data-lab="ほか 2 件の項目">ほか 2 件の項目（クリックで折りたたむ）</div><div class="piled">'
                      '<div class="card mini s-todo self" data-ref="i:R-2">', drawn(led))
        self.assertEqual(drawn(led).count("（クリックで折りたたむ）"), 1)            # and not the box of the finished items
        fewer = opened(with_added(self.many_items(15), script=SHAPE), OPEN_ALL)
        self.assertEqual([box[0] for box in shape(fewer)["boxes"] if box[2] == "R"],
                         [f"item:R-{number}" for number in range(1, 16)] + ["pile:R"])
        self.assertEqual(stat(fewer)["rest"], "0")


def another_stamp(page: Path) -> None:
    """Put another stamp beside the page: for the page, a new diagram was made after it was opened."""
    page.with_name(diagram.BUILT_NAME).write_text(diagram.BUILT_LINE.format(stamp="0" * 16), encoding="utf-8", newline="\n")


def above(dom: str) -> dict[str, bool]:
    """What lies on the canvas beside the diagram: the button of a new diagram, and the time the diagram was made."""
    button = re.search(r'<button class="fresh" id="fresh"([^>]*)>', dom).group(1)
    time = re.search(r'<span class="built" id="built"([^>]*)>', dom).group(1)
    return {"button": "hidden" not in button, "time": "hidden" not in time}


@unittest.skipUnless(BROWSER, NO_BROWSER)
class PageThatStaysOpen(DemoCopy):
    """A page that is open while the records change. It reads the stamp beside it, and so finds out that a new diagram was made."""

    def test_a_page_beside_its_own_stamp_stays_as_it_is(self) -> None:
        page = built(self.fresh(), "--at", TODAY)
        dom = opened(with_added(page, RENEWED))
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual((found["fresh"], found["looks"], found.get("renewed")), ("same", "3", None))    # at 0, 2 and 4 seconds
        self.assertEqual(above(dom), {"button": False, "time": True})
        self.assertIn('<span class="built" id="built">図を作成した日時: 2026-11-13 09:00</span>', dom)
        self.assertNotIn('src="map.built.js', dom)                           # what read the stamp is taken out again
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_a_new_diagram_shows_a_button_in_the_place_of_the_time_and_nothing_moves(self) -> None:
        """The page was opened, and then `ask` wrote a question: the command made the diagram again, with a stamp of its own.
        The button is where the time of the diagram was, 12 from the right edge and 10 from the bottom, and not over the goal."""
        root = self.fresh()
        page = built(root, "--at", TODAY)
        kept = with_added(page, RENEWED + later(ROW))                        # the page as it was opened: it keeps its diagram
        before = stat(opened(kept))
        self.assertEqual(call(root, "ask", "D2", "どちらの案にするか", "推奨は 2 行。読む量が少ない", "--at", "2026-11-12T12:00+09:00",
                              "--by", "画面02")[0], 0)
        dom = opened(kept)
        found = stat(dom)
        self.assertEqual((before["fresh"], found["fresh"], found.get("renewed")), ("same", "new", None))
        self.assertEqual((before["button"], found["button"]), ("", "12,10,true,false"))
        self.assertEqual(above(dom), {"button": True, "time": False})
        self.assertIn('<button class="fresh" id="fresh" title="クリックすると、新しい図に切り替わります">新しい図があります</button>', dom)
        same = ("row", "zoom", "pan", "world-w", "world-h", "boxes", "arrows")
        self.assertEqual({name: found[name] for name in same}, {name: before[name] for name in same})
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        new = opened(page)                                                   # the page in the folder is the new diagram
        self.assertEqual((stat(new)["fresh"], above(new)), ("same", {"button": False, "time": True}))
        self.assertIn("どちらの案にするか", new)
        self.assertNotIn("どちらの案にするか", dom)

    def test_the_button_is_in_the_language_of_the_page(self) -> None:
        page = built(self.fresh(), "--at", TODAY, lang="en")
        another_stamp(page)
        dom = opened(page)
        self.assertIn('<button class="fresh" id="fresh" title="Click to load the new map">A new map is ready</button>', dom)
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_a_page_that_nobody_sees_is_loaded_again_once(self) -> None:
        page = built(self.fresh(), "--at", TODAY)
        another_stamp(page)
        dom = opened(with_added(page, RENEWED, head=NOT_SEEN))
        found = stat(dom)
        # the first look loads it again. The stamp in the folder still is not the one of the page: the later looks show the button
        self.assertEqual((found["renewed"], found["looks"], found["fresh"]), ("1", "3", "new"))
        self.assertEqual(above(dom), {"button": True, "time": False})
        self.assertIn('data-loads="2"', opened(with_added(page, head=NOT_SEEN + LOADS)))        # really loaded again, and only once
        self.assertIn('data-loads="1"', opened(with_added(page, head=LOADS)))                   # a page that is seen is not

    def test_a_tab_that_keeps_nothing_is_not_loaded_again_by_itself(self) -> None:
        """It could not know that it was loaded again already, and would load itself again at every look."""
        page = built(self.fresh(), "--at", TODAY)
        another_stamp(page)
        dom = opened(with_added(page, RENEWED, head=NOT_SEEN + NO_STORAGE))
        self.assertEqual((stat(dom).get("renewed"), stat(dom)["fresh"], above(dom)), (None, "new", {"button": True, "time": False}))

    def test_a_page_that_nobody_sees_stays_as_it_is_beside_its_own_stamp(self) -> None:
        page = built(self.fresh(), "--at", TODAY)
        dom = opened(with_added(page, RENEWED, head=NOT_SEEN + LOADS))
        self.assertEqual((stat(dom)["fresh"], stat(dom).get("renewed")), ("same", None))
        self.assertIn('data-loads="1"', dom)

    def test_a_page_the_user_comes_back_to_is_loaded_again_at_once(self) -> None:
        """Seen when it opens: the button. Not seen from 1 second on, seen again at 1.5 seconds: a look, and the new diagram."""
        page = built(self.fresh(), "--at", TODAY)
        another_stamp(page)
        turn = "setTimeout(()=>{{window.notSeen={};document.dispatchEvent(new Event('visibilitychange'));}},{});"
        dom = opened(with_added(page, RENEWED + turn.format("true", 1000) + turn.format("false", 1500), head=SEEN_OR_NOT))
        found = stat(dom)
        self.assertEqual((found["renewed"], found["looks"]), ("1", "4"))     # the looks: at 0, at 1.5 (back), at 2 and at 4 seconds
        # the tab was left and nobody came back: the next look, at 2 seconds, loads it again
        dom = opened(with_added(page, RENEWED + turn.format("true", 1000), head=SEEN_OR_NOT))
        self.assertEqual((stat(dom)["renewed"], stat(dom)["looks"]), ("1", "3"))
        # nobody left: the button, and no look between the usual ones
        dom = opened(with_added(page, RENEWED, head=SEEN_OR_NOT))
        self.assertEqual((stat(dom).get("renewed"), stat(dom)["looks"], stat(dom)["fresh"]), (None, "3", "new"))

    def test_after_a_look_a_page_that_is_seen_counts_as_seen(self) -> None:
        """The user came back and the diagram was still the same. A diagram made after that shows the button."""
        page = built(self.fresh(), "--at", TODAY)
        then = "window.branchrailBuilt('0000000000000000');$('stat').dataset.then=$('stat').dataset.fresh;"
        found = stat(opened(with_added(page, RENEWED + "away=true;" + later(then))))
        self.assertEqual((found["then"], found.get("renewed")), ("new", None))
        found = stat(opened(with_added(page, RENEWED + later("away=true;" + then))))            # control: left, and no look since
        self.assertEqual((found["then"], found.get("renewed")), ("loaded", "1"))

    def test_a_page_that_stays_unseen_is_loaded_again_for_a_diagram_made_later(self) -> None:
        """Nobody sees the tab, and the first look finds the diagram of the page. The tab is still not seen after that look."""
        page = built(self.fresh(), "--at", TODAY)
        then = "window.branchrailBuilt('0000000000000000');$('stat').dataset.then=$('stat').dataset.fresh;"
        found = stat(opened(with_added(page, RENEWED + later(then), head=NOT_SEEN)))
        self.assertEqual((found["then"], found["renewed"]), ("loaded", "1"))

    def test_a_press_on_the_button_loads_the_new_diagram(self) -> None:
        page = built(self.fresh(), "--at", TODAY)
        another_stamp(page)
        found = stat(opened(with_added(page, RENEWED + later("$('fresh').click();"))))
        self.assertEqual((found["fresh"], found["renewed"]), ("new", "1"))
        first_time = later("if(sessionStorage.getItem('loads')==='1')$('fresh').click();")
        self.assertIn('data-loads="2"', opened(with_added(page, first_time, head=LOADS)))       # really loaded again

    def test_with_the_panel_open_the_button_of_a_new_diagram_is_beside_it(self) -> None:
        """8 left of the bottom left corner of the panel, at the bottom of the canvas, and in its place again as the panel
        closes. The panel of the alternatives leaves no room beside it, nor does a narrow page: the button lies over the
        bottom of the panel, and the panel leaves room for it. Each line: where the button is, how far from the right edge
        and from the bottom, how far from the panel, how high it lies, and the room that the panel leaves at its bottom.
        Negative control: without a new diagram, the time stays at the bottom right, under the panel, as it was."""
        page = built(self.fresh(), "--at", TODAY)
        place = later(
            "{const c=$('corner'), p=$('docs'), d=$('stat').dataset, out={}, at=()=>[d.freshAt||'',vp.clientWidth-c.offsetLeft-c.offsetWidth,"
            "vp.clientHeight-c.offsetTop-c.offsetHeight,d.freshAt==='beside'?p.offsetLeft-(c.offsetLeft+c.offsetWidth):'',getComputedStyle(c).zIndex,"
            "getComputedStyle(p).paddingBottom].join(' | '), chip=()=>root.querySelector(`[data-chip='ask']`).click();"
            "const run=(n,f)=>{f();out[n]=at();};run('closed',()=>{});run('details',()=>press(boxes.get('item:A5').el));"
            "run('closed again',()=>p.querySelector('[data-close]').click());run('a list',chip);"
            "run('the alternatives',()=>{chip();press(frames.get('D2').head);});run('closed at last',()=>p.querySelector('[data-close]').click());"
            "d.places=JSON.stringify(out);}")
        another_stamp(page)
        found = stat(opened(with_added(page, script=place), "?anim=0"))
        self.assertNotIn("error", found)
        # beside the panel: 10 from the right edge to the panel, the panel 400 wide, and 8 from the panel to the button
        self.assertEqual(json.loads(found["places"]), {
            "closed": "right | 12 | 10 |  | 6 | 16px", "details": "beside | 418 | 10 | 8 | 6 | 16px", "closed again": "right | 12 | 10 |  | 6 | 16px",
            "a list": "beside | 418 | 10 | 8 | 6 | 16px", "the alternatives": "over | 12 | 10 |  | 8 | 52px",
            "closed at last": "right | 12 | 10 |  | 6 | 16px"})
        narrow = json.loads(stat(opened(with_added(page, script=place, head=NARROW), "?anim=0"))["places"])
        self.assertEqual((narrow["details"].split(" | ")[0], narrow["details"].split(" | ")[4:]), ("over", ["8", "52px"]))
        # a canvas 640 wide: beside the panel, the button would lie over the row of the checks at the bottom left (?break=1
        # shows the row). Negative control: the demo has no mistake, so no row, and the button is beside the panel
        small = json.loads(stat(opened(with_added(page, script=place), "?anim=0&break=1", (662, 850)))["places"])
        self.assertEqual(small["details"].split(" | ")[0], "over")
        small = json.loads(stat(opened(with_added(page, script=place), "?anim=0", (662, 850)))["places"])
        self.assertEqual(small["details"].split(" | ")[0], "beside")
        own = re.search(r'"stamp":"([0-9a-f]{16})"', page.read_text(encoding="utf-8")).group(1)
        page.with_name(diagram.BUILT_NAME).write_text(diagram.BUILT_LINE.format(stamp=own), encoding="utf-8", newline="\n")
        same = json.loads(stat(opened(with_added(page, script=place), "?anim=0"))["places"])
        self.assertEqual({name: value.split(" | ")[0] + " " + value.split(" | ")[4] for name, value in same.items()},
                         dict.fromkeys(same, "right 6"))

    def test_loaded_again_for_a_new_diagram_the_page_shows_what_was_looked_at(self) -> None:
        """The page is loaded again with the button. Before, it keeps what the user looks at for the tab, and after the new
        diagram is drawn, it gives that back once. The details of a row of the list of the items that wait, with the button
        back to the list and to the rows beside it, at the zoom and the place where they were, and the list count pressed.
        The documents of the project, moved down in the panel, and the box in the middle of the screen. The alternatives of D2.
        The legend and the pictures over each other are not kept, and what was kept is gone after it was given back."""
        page = built(self.fresh(), "--at", TODAY)
        another_stamp(page)
        at = "at=k=>{const b=rectOf(k);return [Math.round(b.x*z+tx),Math.round(b.y*z+ty)].join();}, s=sessionStorage"
        after = ("d.now=JSON.stringify({was:JSON.parse(s.getItem('was')),is:[z.toFixed(3),at(JSON.parse(s.getItem('was'))[1]),$('docs').scrollTop],"
                 "kept:d.restored||'',panel:$('docs').hidden?'':$('docs').querySelector('.dh b').textContent,of:inPanel()||'',"
                 "back:($('docs').querySelector('.bk')||{}).textContent||'',chips:[...root.querySelectorAll('.chip.act')].map(e=>e.dataset.chip).join(),"
                 "chosen:[...root.querySelectorAll('.self')].map(e=>e.dataset.ref).join(),legend:$('foot').hidden,flip:$('flip').hidden,"
                 "left:s.getItem(KEPT),fit:s.getItem('fit'),closed:(shut(),cam())});")

        def again(before: str) -> dict:
            """Do `before` as the page is loaded for the first time, and press the button. The page loads itself again only
            after this script: in the meantime, note the zoom and the box that the press kept as the mark of the place. The
            second time, after the page is loaded again: what is there. As the panel closes then, the screen goes to where it
            was before the panel opened: the whole diagram, as the page opened the first time."""
            script = later("{" + HANDS + "const d=$('stat').dataset, " + at + ";if(s.getItem('loads')==='1'){s.setItem('fit',cam());" + before
                           + "$('fresh').click();const m=JSON.parse(d.keep).mark;"
                           "s.setItem('was',JSON.stringify([z.toFixed(3),m.key,at(m.key),$('docs').scrollTop]));return;}" + after + "}")
            dom = opened(with_added(page, script=script, head=LOADS), "?anim=0")
            self.assertIn('data-loads="2"', dom)
            self.assertNotIn("error", stat(dom))
            out = json.loads(stat(dom)["now"])
            zoom, key, place, scroll = out.pop("was")
            self.assertEqual(out.pop("is"), [zoom, place, scroll], key)
            self.assertEqual(out.pop("closed"), out.pop("fit"), key)
            return {"mark": key, "scroll": scroll, **out}
        self.assertEqual(again("root.querySelector(`[data-chip='ask']`).click();$('docs').querySelector(`[data-go='i:A5']`).click();"
                               "zoomAt(300,300,z*1.2);tx-=50;ty+=20;view();$('lgbtn').click();"), {
            "mark": "item:A5", "scroll": 0, "kept": "mark", "panel": "項目の詳細", "of": "i:A5", "back": "一覧へ戻る前へ1 / 2次へ",
            "chips": "ask", "chosen": "i:A5", "legend": True, "flip": True, "left": None})
        documents = again("press(boxes.get('goal').el);")
        self.assertEqual({k: v for k, v in documents.items() if k != "mark"}, {
            "scroll": 0, "kept": "mark", "panel": "このプロジェクトの方針", "of": "", "back": "", "chips": "", "chosen": "",
            "legend": True, "flip": True, "left": None})
        self.assertNotIn(documents["mark"], ("goal", ""))                # no box is chosen: the box in the middle marks the place
        step = again("press(frames.get('S3').head);$('docs').scrollTop=150;")
        self.assertEqual({k: v for k, v in step.items() if k != "scroll"}, {
            "mark": "frame:S3", "kept": "mark", "panel": "ステップの詳細", "of": "i:S3", "back": "", "chips": "", "chosen": "i:S3",
            "legend": True, "flip": True, "left": None})
        self.assertGreater(step["scroll"], 100)                          # how to work in the step was moved down, and is again
        self.assertEqual(again("press(frames.get('D2').head);$('docs').querySelector('.rn button').click();"), {
            "mark": "frame:D2", "scroll": 0, "kept": "mark", "panel": "案を比べる", "of": "i:D2", "back": "", "chips": "",
            "chosen": "i:D2", "legend": True, "flip": True, "left": None})
        listed = again("root.querySelector(`[data-chip='findings']`).click();")
        self.assertEqual({k: v for k, v in listed.items() if k != "mark"}, {
            "scroll": 0, "kept": "mark", "panel": "警告", "of": "", "back": "", "chips": "findings", "chosen": "",
            "legend": True, "flip": True, "left": None})

    def test_a_box_that_moved_in_the_new_diagram_is_where_it_was_on_the_screen(self) -> None:
        """B3 is chosen, at 100 %. Then its frame B is given a long text of what to do next, which makes the head of the frame
        higher, and the new diagram has B3 further down. The page
        loaded again has B3 where it was on the screen, at the same zoom, with its details. Positive control: the place as it
        was would show B3 further down. Negative controls: with B folded (by hand, in the browser), B3 has no box, and the
        place is given back as it was. What the browser keeps for the tab that is not what the page kept, and a browser that
        keeps nothing, give the diagram as it opens."""
        root = self.fresh()
        take = later("{press(boxes.get('item:B3').el);zoomAt(400,400,1);keep();}")
        kept = stat(opened(with_added(built(root, "--at", TODAY), script=take), "?anim=0"))["keep"]
        v = json.loads(kept)
        self.assertEqual((v["chosen"], v["mark"]["key"], v["panel"]["kind"], v["panel"]["of"]), ("i:B3", "item:B3", "detail", "i:B3"))
        edit(I + "B.md", "next:", "next: " + "言い換えた質問でも上位 5 件に正解が入るように、単語の一致と意味の近さの結果を混ぜる重みを決める。" * 3)(root)
        page = built(root, "--at", TODAY)
        given = "<script>sessionStorage.setItem('branchrail-map:'+location.pathname+':kept',%s);</script>"
        look = later("{const b=boxes.get('item:B3'), d=$('stat').dataset;d.chosenBox=JSON.stringify({z:+z.toFixed(4),tx,ty,x:b.x,y:b.y,kept:d.restored||'',"
                     "detail:d.detail||'',chosen:[...root.querySelectorAll('.self')].map(e=>e.dataset.ref).join(),"
                     "left:(()=>{try{return sessionStorage.getItem(KEPT);}catch(_){return 'no storage';}})()});}")
        dom = opened(with_added(page, script=look, head=given % json.dumps(kept)), "?anim=0")
        self.assertNotIn("error", stat(dom))
        b3 = json.loads(stat(dom)["chosen-box"])
        self.assertEqual((b3["kept"], b3["z"], b3["detail"], b3["chosen"], b3["left"]), ("mark", round(v["z"], 4), "i:B3", "i:B3", None))
        self.assertLess(abs(b3["x"] * b3["z"] + b3["tx"] - v["mark"]["x"]), 1)
        self.assertLess(abs(b3["y"] * b3["z"] + b3["ty"] - v["mark"]["y"]), 1)
        old_y = (v["mark"]["y"] - v["ty"]) / v["z"]
        self.assertGreater((b3["y"] - old_y) * v["z"], 24)                 # the place as it was: B3 is further down
        folded = "<script>localStorage.setItem('branchrail-map:'+location.pathname+':fold','{\"B\":1}')</script>"
        b3 = json.loads(stat(opened(with_added(page, script=look.replace("const b=boxes.get('item:B3')", "const b={x:0,y:0}"),
                                               head=given % json.dumps(kept) + folded), "?anim=0"))["chosen-box"])
        self.assertEqual((b3["kept"], b3["z"], round(b3["tx"]), round(b3["ty"])), ("place", round(v["z"], 4), round(v["tx"]), round(v["ty"])))
        plain = stat(opened(with_added(page, script=look.replace("const b=boxes.get('item:B3')", "const b={x:0,y:0}")), "?anim=0"))
        for name, head in (("another text", given % json.dumps("{not what was kept")), ("nothing kept", NO_STORAGE)):
            with self.subTest(name):
                found = stat(opened(with_added(page, script=look.replace("const b=boxes.get('item:B3')", "const b={x:0,y:0}")
                                               + later("try{keep();restore();$('stat').dataset.safe='1';}catch(e){$('stat').dataset.safe=String(e);}"),
                                               head=head), "?anim=0"))
                self.assertEqual((found.get("error"), found["safe"]), (None, "1"))
                self.assertEqual({k: json.loads(found["chosen-box"])[k] for k in ("kept", "z", "tx", "ty")},
                                 {k: json.loads(plain["chosen-box"])[k] for k in ("kept", "z", "tx", "ty")})

    def test_a_page_without_a_stamp_beside_it_does_not_look_again(self) -> None:
        """A page that was handed over as 1 file."""
        page = built(self.fresh(), "--at", TODAY)
        page.with_name(diagram.BUILT_NAME).unlink()
        dom = opened(page)
        self.assertEqual((stat(dom)["fresh"], stat(dom)["looks"]), ("none", "1"))
        self.assertEqual(above(dom), {"button": False, "time": True})
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_a_stamp_that_is_gone_for_a_moment_does_not_end_the_looking(self) -> None:
        """The stamp was read once: the page is beside a records folder. A look that finds no file is not the last one."""
        page = built(self.fresh(), "--at", TODAY)
        found = stat(opened(with_added(page, "setTimeout(()=>{BUILT='gone.js';},1000);")))
        self.assertEqual((found["fresh"], found["looks"]), ("same", "3"))

    def test_a_page_without_a_stamp_of_its_own_does_not_look(self) -> None:
        """A page made before the diagrams had stamps."""
        page = built(self.fresh(), "--at", TODAY)
        text = page.read_text(encoding="utf-8")
        old = page.with_name("old.html")
        old.write_text(re.sub(r',"stamp":"[0-9a-f]{16}"', "", text), encoding="utf-8", newline="\n")
        self.assertEqual(len(old.read_text(encoding="utf-8")), len(text) - 27)
        another_stamp(page)
        dom = opened(old)
        self.assertEqual((stat(dom).get("fresh"), stat(dom).get("looks")), (None, None))
        self.assertEqual(above(dom), {"button": False, "time": True})
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))


@unittest.skipUnless(BROWSER and GIT, NO_BROWSER if GIT else "git is not installed")
class PageOfARepository(Repo):
    def differ(self, root: Path) -> None:
        """Make the 4 differences: a working place no session ran in, one left after its alternative was dropped,
        commits in a session that updated no item, and a finished branch that is not merged."""
        def place(name: str, branch: str) -> Path:
            git(root, "worktree", "add", "-q", f"../{name}", "-b", branch)
            made_at(self.tmp / name)             # before the session of the records started
            return self.tmp / name
        place("proj-try", "try")
        color = place("proj-color", "color")
        self.run_all(color, ["start", "画面01", "色を付ける", "--at", T0], ["set", "D2", "dropped", "--why", "見にくい", "--at", T0],
                     ["close", "--next", "次", "--at", "2026-11-06T10:10+09:00"], talk="color")
        word = place("proj-word", "word")
        self.run_all(word, ["start", "検索01", "単語で探す", "--at", T0], talk="word")
        self.commit(word, "word.py")
        lines = place("proj-lines", "lines")
        self.commit(lines, "lines.py")
        self.run_all(lines, ["start", "画面02", "2 行で出す", "--at", T0], ["set", "D1", "done", "--at", T0],
                     ["close", "--next", "次", "--at", "2026-11-06T10:10+09:00"], talk="lines")

    def test_the_4_differences_from_git_are_in_the_diagram(self) -> None:
        root = self.repo()
        at, chip = "2026-11-06T12:00+09:00", "[data-chip='drift']"
        shown = lambda dom: re.findall(r'data-chip="drift"[^>]*>.*?<b>(\d+)</b>', dom)               # noqa: E731
        marked = ("$('stat').dataset.noted=[...document.querySelectorAll('.box.ses')].filter(e=>e.querySelector('.m.warn'))"
                  ".map(e=>e.dataset.key+'='+e.querySelector('.m.warn').textContent).sort().join(' ');")
        before = opened(with_added(built(root, "--at", at), script=marked), "?click=" + chip)
        self.assertEqual((shown(before), stat(before)["drift"], stat(before)["noted"]), (["0"], "0", ""))    # negative control
        self.differ(root)
        beside = ("setTimeout(()=>{const d=$('docs').getBoundingClientRect();$('stat').dataset.beside=[...document.querySelectorAll("
                  "'.box.ses.on')].map(e=>e.getBoundingClientRect()).map(r=>r.left>=0&&r.right<=d.left?1:0).join('');},1500);")
        page = with_added(built(root, "--at", at), script=marked + beside)
        dom = opened(page, "?anim=0&click=" + chip)
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual((shown(dom), found["drift"]), (["4"], "4"))
        panel = side(dom)
        self.assertIn("<b>git とのずれ</b>", panel)
        self.assertIn("記録と、git のワークツリー・ブランチが違っている箇所", panel)
        for label, said in (("記録にないワークツリー", "ワークツリー `../proj-try` が、記録にありません"),
                            ("中止したのに残っているワークツリー", "ワークツリー `../proj-color` が残っています"),
                            ("コミットがあるのに項目の更新がないセッション", "ブランチ `word` に、セッションの開始より後のコミットがあります"),
                            ("完了なのにマージされていないブランチ", "ブランチ `lines` が `main` にマージされていません")):
            with self.subTest(label):
                self.assertRegex(panel, r"<li[^>]*><b>" + re.escape(label) + r"</b><br>[^<]*" + re.escape(said))
        self.assertEqual(panel.count("<li"), 4)
        self.assertEqual(sorted(re.findall(r'<li data-go="([^"]+)">', panel)), ["s:検索01", "s:画面02"])
        self.assertEqual(found["noted"], "ses:検索01=警告 1 ses:画面02=警告 1")      # the boxes of the 2 sessions say so
        self.assertEqual(found["beside"], "11")                                  # and they are beside the panel, not under it
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        went = opened(page, "?click=" + chip + "&click=" + "[data-go]")
        self.assertIn(stat(went)["went"], ("s:検索01", "s:画面02"))
        english = opened(built(root, "--at", at, lang="en"), "?click=" + chip)
        self.assertIn("<b>Differences from git</b>", side(english))
        self.assertIn("<b>worktrees not in the records</b>", side(english))
        self.assertEqual((shown(english), counts(english)), (["4"], dict.fromkeys(MUST_BE_0, 0)))


@unittest.skipUnless(BROWSER, NO_BROWSER)
class PageOfAProjectJustMade(Temp):
    def test_4_steps_with_nothing_in_them(self) -> None:
        root = self.tmp / "new"
        root.mkdir()
        self.assertEqual(call(root, "init", "--lang", "ja", "--goal", "図を確かめる")[0], 0)
        dom = opened(built(root))
        self.assertNotIn("error", stat(dom))
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        self.assertEqual(counts(dom, ("arrows", "boxes", "frames", "steps", "sessions", "world-w")),
                         {"arrows": 4, "boxes": 1, "frames": 4, "steps": 4, "sessions": 0, "world-w": 1256})
        self.assertRegex(dom, r'<div class="stat" id="stat" hidden=""')         # nothing to say: the row is not shown

    def test_a_project_without_items_has_a_guide_under_the_diagram(self) -> None:
        """Just made, the project has its 4 steps and no item: 16 under the middle of the bottom of the diagram, 1 line says how
        to start, with the name of the first step. It goes with the diagram as the screen moves, and all of it is on the
        canvas. A session that is started is not an item: the guide stays. Without a step, it says how to start without one.
        Negative controls: with 1 item there is no guide, nor in the demo."""
        where = later("{const g=$('guide'), b=bounds([...boxes.values(),...frames.values()]), r=g.getBoundingClientRect(), v=vp.getBoundingClientRect();"
                      "const at={shown:!g.hidden,text:g.textContent,middle:r.left+r.width/2-v.left-(b.x+b.w/2)*z-tx,below:r.top-v.top-((b.y+b.h)*z+ty),"
                      "inside:r.left>=v.left&&r.right<=v.right&&r.bottom<=v.bottom};"
                      "tx+=40;ty+=30;view();const s=g.getBoundingClientRect();at.moved=[Math.round(s.left-r.left),Math.round(s.top-r.top)];"
                      "$('stat').dataset.at=JSON.stringify(at);}")
        root = self.tmp / "new"
        root.mkdir()
        self.assertEqual(call(root, "init", "--lang", "ja", "--goal", "図を確かめる")[0], 0)
        start = "AI に /branchrail と伝えると、「準備」のステップから作業が始まります。ステップの名前をクリックすると、進め方を表示します"

        def guide(lang: str = "ja") -> dict:
            dom = opened(with_added(built(root, lang=lang), script=where), "?anim=0")
            self.assertNotIn("error", stat(dom))
            self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
            return json.loads(stat(dom)["at"])
        at = guide()
        self.assertEqual((at["shown"], at["text"], at["inside"], at["moved"]), (True, start, True, [40, 30]))
        self.assertLess(abs(at["middle"]), 1.5)
        self.assertLess(abs(at["below"] - 16), 1.5)
        self.assertEqual(guide("en")["text"], "Tell the AI /branchrail, and the work starts with the step 準備. Click the name of a step to "
                                              "read how to work in it")     # the name of the step is that of the records
        self.assertEqual(call(root, "start", "s1", "はじめる")[0], 0)
        at = guide()
        self.assertEqual((at["shown"], at["text"]), (True, start))
        self.assertEqual(call(root, "add", "S1", "決まりを書く", "--by", "s1")[0], 0)
        self.assertEqual(guide()["shown"], False)
        bare = self.tmp / "bare"
        bare.mkdir()
        self.assertEqual(call(bare, "init", "--lang", "ja", "--goal", "図を確かめる")[0], 0)
        for item in (bare / "branchrail" / "items").glob("*.md"):
            item.unlink()
        dom = opened(with_added(built(bare), script=where), "?anim=0")
        self.assertEqual(json.loads(stat(dom)["at"])["text"], "AI に /branchrail と伝えると、作業が始まります")
        demo = self.tmp / "demo"
        shutil.copytree(DEMO, demo, ignore=shutil.ignore_patterns("_*"))
        self.assertEqual(json.loads(stat(opened(with_added(built(demo, "--at", TODAY), script=where), "?anim=0"))["at"])["shown"], False)

    def around(self, lang: str = "ja") -> Path:
        """The page of a project where an arrow comes to the side of a box with another box on its way.

        The branch X is finished: it starts folded. Its session carried Q1 over, which is in the next step, in the
        branch on the right. The branch on the left has a session in progress, whose box is as high as Q1.
        """
        root = self.tmp / f"around-{lang}"
        root.mkdir()
        day1, day2 = "2026-11-06T09:{}+09:00", "2026-11-07T09:{}+09:00"
        for argv in (["init", "--lang", "ja", "--goal", "図を確かめる"],
                     ["start", "one", "終わる枝を進める", "--at", day1.format("00")],
                     ["add", "S3", "終わる枝", "--id", "X", "--by", "one", "--at", day1.format("10")],
                     ["add", "X", "終わる項目", "--id", "X1", "--by", "one", "--at", day1.format("10")],
                     ["add", "S4", "左の枝", "--id", "P", "--by", "one", "--at", day1.format("10")],
                     ["add", "P", "左の項目", "--id", "P1", "--by", "one", "--at", day1.format("10")],
                     ["add", "S4", "右の枝", "--id", "Q", "--by", "one", "--at", day1.format("10")],
                     ["add", "Q", "持ち越す項目", "--id", "Q1", "--by", "one", "--at", day1.format("10")],
                     ["set", "X1", "done", "--by", "one", "--at", day1.format("20")],
                     ["set", "X", "done", "--by", "one", "--at", day1.format("30")],
                     ["close", "--next", "右の枝に進む", "--carry", "Q1", "--by", "one", "--at", day1.format("50")],
                     ["start", "two", "左の枝を進める", "--at", day2.format("00")],
                     ["set", "P1", "doing", "--next", "進める", "--by", "two", "--at", day2.format("10")]):
            code, _, err = call(root, *argv)
            self.assertEqual(code, 0, f"{argv}: {err}")
        return built(root, "--at", "2026-11-07T10:00+09:00", lang=lang)

    def test_an_arrow_goes_around_a_box_on_the_way_of_its_last_part(self) -> None:
        page = self.around()
        for query, around, folded, over in (("", "1", "1", 0), (OPEN_ALL, "1", "0", 0), ("?around=0", "0", "1", 1),
                                            (OPEN_ALL + "&around=0", "0", "0", 1)):
            with self.subTest(query):
                dom = opened(page, query)
                found = stat(dom)
                self.assertNotIn("error", found)
                self.assertEqual((found["around"], found["folded"], found["arrows"]), (around, folded, "6"))
                self.assertEqual(counts(dom), {**dict.fromkeys(MUST_BE_0, 0), "over": over})

    def test_the_button_turns_the_way_around_off_and_on_and_the_browser_keeps_it(self) -> None:
        page = self.around()
        hint = "矢印が箱の横に入る所にほかの箱があるときは、その箱の上か下を通します。クリックすると、あり・なしを切り替えます"
        on = {"class": "", "title": f"矢印の回り道: あり。{hint}", "aria-label": "矢印の回り道: あり", "aria-pressed": "true",
              "picture": "ic-around"}
        off = {"class": "", "title": f"矢印の回り道: なし。{hint}", "aria-label": "矢印の回り道: なし", "aria-pressed": "false",
               "picture": "ic-through"}
        dom = opened(page)
        self.assertEqual(around_button(dom), on)
        self.assertEqual((drawn(dom).count("<svg class=\"ic-around\""), drawn(dom).count("<svg class=\"ic-through\"")), (1, 0))
        self.assertEqual(counts(dom, ("external", "cut")), {"external": 0, "cut": 0})        # the picture is in the page
        read = "setTimeout(()=>{$('stat').dataset.kept=String(localStorage.getItem(KEY+':around'));},1000);"
        press = "?click=" + "[data-act='around']"
        dom = opened(with_added(page, script=read), press)
        found = stat(dom)
        self.assertEqual((found["around"], found["over"], found["kept"]), ("0", "1", "0"))
        self.assertEqual(around_button(dom), off)
        self.assertEqual((drawn(dom).count("<svg class=\"ic-around\""), drawn(dom).count("<svg class=\"ic-through\"")), (0, 1))
        kept = "<script>localStorage.setItem('branchrail-map:'+location.pathname+':around','0')</script>"
        again = with_added(page, script=read, head=kept)          # as the browser kept it: off. The button turns it on
        dom = opened(again)
        found = stat(dom)
        self.assertEqual((found["around"], found["over"], found["kept"], around_button(dom)), ("0", "1", "0", off))
        dom = opened(again, press)
        found = stat(dom)
        self.assertEqual((found["around"], found["over"], found["kept"], around_button(dom)), ("1", "0", "1", on))
        english = around_button(opened(self.around("en")))
        self.assertEqual((english["aria-label"], english["picture"]), ("Arrows go around boxes: on", "ic-around"))

    def test_the_steps_stay_in_1_row_when_a_session_works_in_2_of_them(self) -> None:
        """The session `two` updates an item of step 1 and an item of step 2, so it belongs to no step: it is under the goal.

        The 4 steps stay in their order, each joined to the next. Only step 1 had a session before `two`, so only it joins `two`.
        """
        root = self.tmp / "steps"
        root.mkdir()
        for argv in (["init", "--lang", "ja", "--goal", "図を確かめる"],
                     ["start", "one", "準備する", "--at", "2026-11-06T09:00+09:00"],
                     ["add", "S1", "決まりを書く", "--id", "P1", "--by", "one", "--at", "2026-11-06T09:10+09:00"],
                     ["set", "P1", "doing", "--next", "書く", "--by", "one", "--at", "2026-11-06T09:20+09:00"],
                     ["close", "--next", "設計に進む", "--by", "one", "--at", "2026-11-06T10:00+09:00"],
                     ["start", "two", "準備を終えて設計を始める", "--at", "2026-11-07T09:00+09:00"],
                     ["add", "S2", "形を決める", "--id", "Q1", "--by", "two", "--at", "2026-11-07T09:10+09:00"],
                     ["set", "Q1", "doing", "--next", "案を出す", "--by", "two", "--at", "2026-11-07T09:20+09:00"],
                     ["set", "P1", "hold", "--why", "後で書く", "--by", "two", "--at", "2026-11-07T09:30+09:00"]):
            code, _, err = call(root, *argv)
            self.assertEqual(code, 0, f"{argv}: {err}")
        dom = opened(with_added(built(root, "--at", "2026-11-07T10:00+09:00"), script=SHAPE))
        drawn = shape(dom)
        self.assertEqual(drawn["frames"], [[step, 1, ""] for step in ("S1", "S2", "S3", "S4")])
        self.assertEqual(drawn["boxes"], [["goal", "goal", ""], ["ses:one", "ses", "S1"], ["item:P1", "card", "S1"],
                                          ["item:Q1", "card", "S2"], ["ses:two", "ses", ""]])
        self.assertEqual(drawn["edges"], [
            ["goal", "frame:S1", "fork", ""], ["frame:S1", "frame:S2", "seq", "step"], ["frame:S2", "frame:S3", "seq", "step"],
            ["frame:S3", "frame:S4", "seq", "step"], ["frame:S1", "ses:two", "merge", ""],
            ["ses:two", "item:P1", "work", ""], ["ses:two", "item:Q1", "work", ""]])
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))


def branch_frames(dom: str) -> dict[str, list[str]]:
    """The frames on the page, each with its classes."""
    world = dom.split('id="world"')[1].split('id="branchrail-data"')[0]
    return {frame: classes.split() for classes, frame in re.findall(r'<div class="frame ([^"]*)" data-br="([^"]*)"', world)}


def is_open(dom: str, frame: str) -> bool:
    return "folded" not in branch_frames(dom).get(frame, ["folded"])


@unittest.skipUnless(BROWSER, NO_BROWSER)
class PageOfManyBranches(unittest.TestCase):
    """Made-up records with 10 to 90 branches under 1 step (tests/make_branches.py).

    What the limit counts (the boxes, and the rows inside the boxes) stays at 60, or at 100 when branches have items
    that wait for a decision, however many items there are. Negative control: 10 branches with 2 such items stay at 60.
    """
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="branchrail-branches-")).resolve()
        cls.addClassCleanup(remove_tree, cls.tmp)
        cls.pages: dict[str, Path] = {}
        for name, branches, around in (("10", 10, False), ("15", 15, False), ("16", 16, False), ("16 around", 16, True),
                                       ("30", 30, False), ("90", 90, False)):
            root = cls.tmp / name.replace(" ", "-")
            make_branches.make(root, branches, around=around)
            cls.pages[name] = built(root, "--at", make_branches.AT)
        cls.scanned = {name: opened(with_added(cls.pages[name], script=SCAN)) for name in ("10", "30", "90")}

    def data(self, name: str) -> dict:
        text = self.pages[name].read_text(encoding="utf-8")
        return json.loads(re.search(r'id="branchrail-data">(.*?)</script>', text, re.S).group(1))

    def test_what_is_shown_stays_inside_the_limit(self) -> None:
        """374, 1,114 and 3,334 items. As the page opens, and inside each of its frames.

        Inside a frame, the limit counts what is inside it. The boxes beside it come on top: 14 at most, the 1 box of the
        branches that are not shown among them. No count of the checks is over 0 inside any frame.
        The rows of branches go on in the next lines: the diagram is about half as wide as with every row in 1 line.
        """
        for name, items, asks, boxes, shown, views, most, beside, size, flat in (
                ("10", 374, 2, 42, 58, 44, 59, 9, (3720, 2333), 6404), ("30", 1114, 13, 83, 99, 126, 99, 14, (5568, 2729), 10408),
                ("90", 3334, 42, 59, 99, 380, 100, 14, (4636, 2245), 8852)):   # 2 frames have 2 high boxes: those are side by side
            with self.subTest(name):
                d, dom = self.data(name), self.scanned[name]
                self.assertEqual((len(d["items"]), len(d["top"]["ask"])), (items, asks))
                self.assertEqual(views, 1 + sum(1 for i in d["items"] if i.get("frame")))
                found = stat(dom)
                self.assertNotIn("error", found)
                self.assertEqual(counts(dom, ("boxes", "shown", "scan-views", "scan-max", "scan-beside")),
                                 {"boxes": boxes, "shown": shown, "scan-views": views, "scan-max": most, "scan-beside": beside})
                self.assertEqual(found["scan-bad"], "")
                self.assertLessEqual(max(shown, most), 60 if asks <= 2 else 100)
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
                self.assertEqual((int(found["world-w"]), int(found["world-h"])), size)
                self.assertEqual(counts(opened(self.pages[name], "?wrap=0"), ("boxes", "shown", "world-w")),
                                 {"boxes": boxes, "shown": shown, "world-w": flat})

    def test_another_limit_can_be_asked_for(self) -> None:
        """1 number is the limit for every branch. With 2, the second is for the branches that wait for a decision."""
        for query, boxes, shown in (("?budget=60", 59, 59), ("?budget=100", 83, 99), ("?budget=40,60", 59, 59), ("?budget=30", 30, 30)):
            with self.subTest(query):
                self.assertEqual(counts(opened(self.pages["30"], query), ("boxes", "shown")), {"boxes": boxes, "shown": shown})

    def test_the_branch_with_the_newest_question_is_open(self) -> None:
        for name in ("10", "30", "90"):
            with self.subTest(name):
                asked = [(max(h["time"] for h in i["history"] if h["word"] == "ask"), i["id"], i["parent"])
                         for i in self.data(name)["items"] if i["status"] == "ask"]
                _, newest, above = max(asked)
                self.assertTrue(is_open(self.scanned[name], above) and is_open(self.scanned[name], newest), (above, newest))
        # with 42 items that wait for a decision, not every branch that has one is open: the oldest are 1 box, or not shown
        _, oldest, above = min((max(h["time"] for h in i["history"] if h["word"] == "ask"), i["id"], i["parent"])
                               for i in self.data("90")["items"] if i["status"] == "ask")
        self.assertFalse(is_open(self.scanned["90"], above))

    def test_of_many_branches_side_by_side_14_are_shown_and_the_others_are_1_box(self) -> None:
        """15 branches: all are shown. 16: 14 and the 1 box of the 2 others. The branches that wait for a decision come first."""
        for name, hidden, there in (("10", 0, 10), ("15", 0, 15), ("16", 2, 14), ("30", 16, 14), ("90", 76, 14)):
            with self.subTest(name):
                dom = self.scanned[name] if name in self.scanned else opened(with_added(self.pages[name], script=OTHERS))
                frames = branch_frames(dom)
                self.assertEqual(sum(1 for frame in frames if re.fullmatch(r"K\d\dx", frame)), there)
                self.assertEqual((stat(dom)["hidden"], "+S3" in frames), (str(hidden), hidden > 0))
                self.assertEqual(re.findall(r'<div class="frame [^"]*more" data-br="\+S3"[^>]*><div class="fhead"><div class="bt">'
                                            r'<span class="ft">([^<]*)</span>', drawn(dom)), [f"ほか {hidden} 本の枝"] if hidden else [])
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
                if name == "16":                    # the 2 without a session in progress whose last update is the oldest
                    self.assertEqual(stat(dom)["others"], "K01x+K09x")
        asks = {i["parent"] for i in self.data("30")["items"] if i["status"] == "ask"}
        self.assertEqual(sorted(asks - set(branch_frames(self.scanned["30"]))), [])          # none of them is among the others
        box = re.search(r'<div class="box morebox"[^>]*>(.*?)</div></div>', drawn(self.scanned["30"])).group(1)
        self.assertEqual(box, 'クリックすると、一覧を表示します<br>セッション 48 件（進行中 23）・中の枝 46<div class="mk">'
                              '<span class="m warn">更新のないセッション 23</span>')
        self.assertIn('<span class="m warn">判断待ち 25</span>',
                      re.search(r'<div class="box morebox"[^>]*>(.*?)</div></div>', drawn(self.scanned["90"])).group(1))

    def test_the_arrows_of_the_branches_that_are_not_shown_go_to_their_1_box(self) -> None:
        """A session before the 16 branches and one after them: the 1 box of the 2 others forks and joins as a branch does.

        An item of a branch that is shown waits for an item of a branch that is not: that arrow starts at the 1 box too.
        In 1 line (?wrap=0), each of the 14 branches and the 1 box has its own arrows, and none of them is over a box (2 were,
        while a long path to a frame was looked at in 19 places only). In more lines, the row has 1 arrow in and 1 out, at
        the dotted line around it. Those 2 arrows are about the 2 branches that are not shown too, and the 1 box is at the
        end of the last line.
        """
        root = self.tmp / "16-around"
        path = root / "branchrail" / "items" / "K16x4-1.md"
        path.write_text(path.read_text(encoding="utf-8").replace("after: []", 'after: ["[[K03x1-1]]"]'), encoding="utf-8", newline="\n")
        page = with_added(built(root, "--at", make_branches.AT), script=SHAPE + LINES)
        for query, forks, joins, over in (("?wrap=0", 15, 15, 0), ("", 1, 1, 0)):
            with self.subTest(query):
                dom = opened(page, query)
                found = stat(dom)
                self.assertNotIn("error", found)
                drawn_shape = shape(dom)
                self.assertIn(["+S3", 2, "S3"], drawn_shape["frames"])
                self.assertIn(["more:S3", "more", "+S3"], drawn_shape["boxes"])
                ends = [["ses:a0", "frame:+S3", "fork", ""], ["frame:+S3", "ses:z9", "merge", ""]] if query else []
                self.assertEqual([edge for edge in drawn_shape["edges"] if "frame:+S3" in edge[:2]],
                                 [*ends, ["frame:+S3", "frame:K16x", "dep", ""]])
                self.assertEqual([sum(1 for edge in drawn_shape["edges"] if edge[i] == session and edge[2] == kind)
                                  for i, session, kind in ((0, "ses:a0", "fork"), (1, "ses:z9", "merge"))], [forks, joins])
                self.assertEqual(counts(dom, ("hidden", "over", "overlap", "frame-overlap", "cut", "external")),
                                 {"hidden": 2, "over": over, "overlap": 0, "frame-overlap": 0, "cut": 0, "external": 0})
        self.assertEqual([edge for edge in drawn_shape["edges"] if edge[2] in ("fork", "merge") and "S3" in edge[0] + edge[1]],
                         [["ses:a0", "around:S3:1", "fork", ""], ["around:S3:1", "ses:z9", "merge", ""]])
        self.assertEqual((found["arounds"], found["around-ids"], found["arounds-fit"], found["around-ends"]),
                         ("1", "fork:17 merge:17", "true", "true"))
        # 8 and 7: the branches that are open are wider than the others, and the widest line is as narrow as it can be
        self.assertEqual((dict(row.split(":") for row in found["lines"].split())["S3"], found["world-w"], found["world-h"]),
                         ("8+7", "5236", "2528"))          # the boxes of S3 beside its sessions
        top = {frame: float(y) for frame, y in re.findall(r'<div class="frame [^"]*" data-br="([^"]*)" style="[^"]*top: (-?[\d.]+)px',
                                                          canvas(dom))}
        self.assertGreaterEqual(top["+S3"], max(top[frame] for frame in top if re.fullmatch(r"K\d\dx", frame)))

    def test_what_is_related_and_not_shown_leaves_the_1_box_of_the_others_bright(self) -> None:
        """Sessions without an update are in the 16 branches that are not shown."""
        dom = opened(self.pages["30"], "?click=" + "[data-chip='stalled']")
        self.assertRegex(drawn(dom), r'<div class="box morebox on" data-key="more:S3"[^>]* data-rel="この中"')
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_a_click_on_a_branch_that_is_1_box_opens_only_that_branch(self) -> None:
        """What the limit counts is what is inside the branch, 28 as before. The 14 boxes beside it come on top of that."""
        page = with_added(self.pages["30"], script=KEPT)
        self.assertFalse(is_open(self.scanned["30"], "K04x"))
        inside = "?click=" + ".foldbox[data-key='fold:K04x']"
        dom = opened(page, inside)
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual((found["at"], found["hash"], found["boxes"], found["shown"], found["beside"], found["world-w"], found["hand"]),
                         ("K04x", "#K04x", "42", "28", "14", "1832", ""))
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        self.assertIn('<div class="crumb" id="crumb"><button data-up="">目的</button> › <button data-up="S3">実装</button> › '
                      '<b>枝 K04x</b></div>', drawn(dom))
        self.assertTrue(is_open(dom, "K04x"))
        self.assertEqual(sorted(frame for frame in branch_frames(dom) if frame.startswith("K04x")), ["K04x", "K04x1", "K04x2", "K04x3", "K04x4"])
        loaded = stat(opened(page, "#K04x"))                 # loaded with the frame in the URL: the same diagram, in the same place
        self.assertEqual([loaded[name] for name in ("at", "boxes", "world-w", "world-h", "zoom", "pan")],
                         [found[name] for name in ("at", "boxes", "world-w", "world-h", "zoom", "pan")])
        wide = stat(opened(page, inside, size=(1920, 1080)))
        self.assertEqual((found["zoom"], wide["zoom"], wide["world-w"]), ("0.51", "0.65", "1832"))     # all of it is there: larger in a larger window
        step = stat(opened(page, inside + "&click=" + ".crumb button[data-up='S3']"))            # the 3 other steps are 1 box each beside it
        self.assertEqual((step["at"], step["hash"], step["boxes"], step["shown"], step["beside"], step["hidden"]),
                         ("S3", "#S3", "76", "97", "3", "16"))
        goal = stat(opened(page, inside + "&click=" + ".crumb button[data-up='']"))
        self.assertEqual((goal["at"], goal["hash"], goal["boxes"], goal["shown"], goal["beside"]), ("", "", "83", "99", "0"))

    def test_inside_a_branch_the_frames_above_are_heads_and_the_branches_beside_are_1_box_each(self) -> None:
        """16 branches under a step that has 2 sessions of its own. Inside K05x, the step is its head and the row of its branches.

        Its sessions and the box of the goal are not there. The 13 branches beside K05x are 1 box each, and the 2 that are
        not shown are 1 box, as from the goal. Only the branches inside K05x have the mark that folds them where they are.
        Negative control: from the goal, the sessions of the step and the box of the goal are there, and no frame is a head only.
        """
        root = self.tmp / "16-inside"
        make_branches.make(root, 16, around=True)
        page = with_added(built(root, "--at", make_branches.AT), script=KEPT + INSIDE + later(SHAPE))
        beside = [f"K{n:02d}x" for n in (1, 2, 4, 6, 7, 8, 10, 11, 12, 13, 14, 15, 16)]
        usual = opened(page)
        view, keys = json.loads(stat(usual)["view"]), [box[0] for box in shape(usual)["boxes"]]
        self.assertEqual((view["up"], view["beside"], view["others"], stat(usual)["beside"]), ([], [], "K03x+K09x", "0"))
        self.assertTrue({"goal", "ses:a0", "ses:z9"} <= set(keys) and {"S1", "S3", "K05x", "K06x"} <= set(view["marks"]))
        self.assertFalse(is_open(usual, "K05x"))
        inside = "?click=" + ".foldbox[data-key='fold:K05x']"
        dom = opened(page, inside)
        found, view, drawn_shape = stat(dom), json.loads(stat(dom)["view"]), shape(dom)
        self.assertNotIn("error", found)
        self.assertEqual((found["at"], found["shown"], found["beside"], found["hidden"]), ("K05x", "18", "14", "2"))
        self.assertEqual((view["up"], view["inUp"], view["others"]), (["S3"], [], "K03x+K09x"))
        self.assertFalse({"goal", "ses:a0", "ses:z9"} & {box[0] for box in drawn_shape["boxes"]})
        self.assertEqual(view["beside"], [f"fold:{branch}" for branch in beside] + ["more:S3"])
        self.assertTrue(set(beside) <= set(view["folded"]) and "K05x" not in view["folded"], view["folded"])
        self.assertEqual(view["row"], sorted([*beside, "K05x"]) + ["+S3"])              # in the order of the records
        self.assertEqual(view["marks"], ["K05x1", "K05x2", "K05x3", "K05x4"])
        self.assertEqual([frame for frame in drawn_shape["frames"] if frame[0] in ("S3", "K05x", "K05x1", "K06x")],
                         [["S3", 1, ""], ["K05x", 2, "S3"], ["K05x1", 3, "K05x"], ["K06x", 2, "S3"]])
        self.assertEqual([frame[0] for frame in drawn_shape["frames"] if frame[1] == 1], ["S3"])          # of the steps, only the one it is in
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        # a branch that is not shown from the goal: inside it, it is among the 14, and the last of them is not
        hidden = opened(page, "?click=.morebox&click=[data-into='K03x']")
        view = json.loads(stat(hidden)["view"])
        self.assertEqual((stat(hidden)["at"], stat(hidden)["beside"], view["others"], "K03x" in view["row"], len(view["row"])),
                         ("K03x", "14", "K05x+K09x", True, 15))
        self.assertEqual(counts(hidden), dict.fromkeys(MUST_BE_0, 0))
        # a click on the box of a branch beside it: that branch is open, and the one that was open is 1 box
        moved = opened(page, inside + "&click=" + ".foldbox[data-key='fold:K07x']")
        view = json.loads(stat(moved)["view"])
        self.assertEqual((stat(moved)["at"], stat(moved)["hash"], "fold:K05x" in view["beside"], "K07x" in view["folded"]),
                         ("K07x", "#K07x", True, False))
        self.assertIn('<button data-up="S3">実装</button> › <b>枝 K07x</b></div>', drawn(moved))
        self.assertEqual(counts(moved), dict.fromkeys(MUST_BE_0, 0))

    def test_the_mark_in_the_head_of_a_frame_opens_it_where_it_is(self) -> None:
        """What is opened by hand is not folded again by the limit, and is counted when the page is loaded again."""
        page = with_added(self.pages["30"], script=KEPT)
        found = stat(opened(page, "?click=" + "[data-fold='K04x']"))
        self.assertEqual((found["at"], found["hash"], found["hand"], found["boxes"], found["shown"]), ("", "", '{"K04x":0}', "86", "102"))
        self.assertEqual(counts(opened(page, "?click=" + "[data-fold='K04x']")), dict.fromkeys(MUST_BE_0, 0))

    def test_a_branch_opened_by_hand_is_counted_and_one_folded_by_hand_stays_folded(self) -> None:
        """K04x and K06x were opened by hand, K29x was folded by hand. The limit opens other branches with what is left."""
        usual = self.scanned["30"]
        self.assertEqual((is_open(usual, "K04x"), is_open(usual, "K06x"), is_open(usual, "K29x"), is_open(usual, "K29x4")),
                         (False, False, True, True))
        kept = ("<script>localStorage.setItem('branchrail-map:'+location.pathname+':fold','{\"K04x\":0,\"K06x\":0,\"K29x\":1}')"
                "</script>")
        dom = opened(with_added(self.pages["30"], head=kept))
        self.assertEqual((is_open(dom, "K04x"), is_open(dom, "K06x"), is_open(dom, "K29x")), (True, True, False))
        self.assertEqual(counts(dom, ("boxes", "shown")), {"boxes": 74, "shown": 98})
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        opened_by_limit = lambda page: sum(1 for frame in branch_frames(page) if re.fullmatch(r"K\d\dx", frame)    # noqa: E731
                                           and frame not in ("K04x", "K06x") and is_open(page, frame))
        self.assertEqual((opened_by_limit(usual), opened_by_limit(dom)), (6, 5))

    def test_a_click_on_the_1_box_of_the_other_branches_lists_them(self) -> None:
        """Each row: the name, the bar of the statuses, the counts, the sessions. First the branches that wait for a decision."""
        page = with_added(self.pages["30"], script=KEPT + OTHERS)
        dom = opened(page, "?click=.morebox")
        found, panel = stat(dom), side(dom)
        self.assertNotIn("error", found)
        self.assertEqual((found["more"], found["at"]), ("16", ""))
        self.assertIn('<div class="dh"><b>ほか 16 本の枝</b><button data-close="">閉じる</button></div>'
                      '<div class="ps">クリックすると、この枝だけを開きます</div><ul class="fl">', panel)
        rows = re.findall(r'<li data-into="([^"]+)">', panel)
        self.assertEqual(sorted(rows), sorted(found["others"].split("+")))
        self.assertNotEqual(rows, sorted(rows))                                  # not in the order of the records
        self.assertRegex(panel, r'<li data-into="K26x"><div class="ct s-doing"><i class="g g-doing"></i><b>K26x 枝 K26x</b></div>'
                                r'<div class="bar">(<i style="[^"]*"></i>)+</div><div class="cnt">完了 9・中止 8・残り 19</div>'
                                r'<div class="up">セッション 4 件（進行中 2）・中の枝 4<div class="mk">'
                                r'<span class="m warn">更新のないセッション 2</span></div></div></li>')
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        self.assertIn('<div class="docs" id="docs" hidden="">', opened(page, "?click=.morebox&click=.morebox"))     # a second click closes it
        into = stat(opened(page, "?click=.morebox&click=[data-into='K10x']"))        # K10x is among the 14 now: 16 others are not shown
        self.assertEqual((into["at"], into["hash"], into["more"], into["hidden"], into["beside"]), ("K10x", "#K10x", "16", "16", "14"))
        # with a list open, the diagram of a branch is all in the part beside the list
        alone, beside = (stat(opened(page, query)) for query in ("#K04x", "?click=[data-chip='ask']&click=.foldbox[data-key='fold:K04x']"))
        self.assertEqual((alone["at"], alone["world-w"], alone["zoom"]), ("K04x", "1832", "0.51"))
        self.assertEqual((beside["at"], beside["world-w"], beside["zoom"], beside["ask"]), ("K04x", "1832", "0.44", "13"))
        self.assertEqual(counts(opened(page, "?click=.morebox&click=[data-into='K10x']")), dict.fromkeys(MUST_BE_0, 0))
        next_one = stat(opened(page, "?click=.morebox&click=[data-into='K10x']&click=[data-into='K12x']"))     # the list is still there
        self.assertEqual((next_one["at"], next_one["hash"]), ("K12x", "#K12x"))
        # 90 branches, 76 of them not shown: those that wait for a decision, those with a session in progress, the others
        many = side(opened(self.pages["90"], "?click=.morebox"))
        grades = [0 if "判断待ち" in row else 1 if "進行中" in row else 2 for row in many.split("<li data-into=")[1:]]
        self.assertEqual((len(grades), grades), (76, sorted(grades)))
        self.assertEqual(sorted(set(grades)), [0, 1, 2])

    def test_a_row_of_a_list_leads_into_a_branch_that_is_1_box_or_not_shown(self) -> None:
        """An item that waits for a decision is a branch inside a branch here. The diagram starts from the branch that it is in."""
        for name, query in (("30", ""), ("90", ""), ("30", "#K29x")):          # from the goal, and from another branch
            with self.subTest(name + query):
                usual, frames = self.scanned[name], branch_frames(self.scanned[name])
                asks = [i for i in self.data(name)["items"] if i["status"] == "ask"]
                folded = [i for i in asks if i["parent"] in frames and not is_open(usual, i["parent"])]
                hidden = [i for i in asks if i["parent"] not in frames]
                self.assertEqual((bool(folded), bool(hidden)), (True, name == "90"))
                for kind, item in (("1 box", folded[0]), *((("not shown", hidden[0]),) if hidden else ())):
                    with self.subTest(kind):
                        dom = opened(with_added(self.pages[name], script=KEPT + SEEN, head=USUAL_MOVEMENT),
                                     f"?click=[data-chip='ask']&click=[data-go='i:{item['id']}']" + query)
                        found = stat(dom)
                        self.assertNotIn("error", found)
                        self.assertEqual((found["at"], found["hash"], found["went"], found["seen"]),
                                         (item["parent"], "#" + item["parent"], "i:" + item["id"], "true"))
                        self.assertRegex(dom, rf'<div class="fhead self" data-ref="i:{item["id"]}">')
                        self.assertEqual((found["cam"], int(found["glided"]) > 0), ("all", True))
                        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        stalled = stat(opened(with_added(self.pages["30"], script=KEPT + SEEN), "?click=[data-chip='stalled']&click=[data-go='s:w001']"))
        self.assertEqual((stalled["at"], stalled["hash"], stalled["went"], stalled["seen"]), ("K01x1", "#K01x1", "s:w001", "true"))

    def test_a_row_of_a_branch_that_is_not_shown_even_in_its_frame_starts_the_diagram_from_it(self) -> None:
        """K01x is 1 of the 2 branches that are not shown. It was carried over, so it has a row. 1 step back is the diagram before."""
        root = self.tmp / "16-carried"
        make_branches.make(root, 16)
        path = root / "branchrail" / "items" / "K01x.md"
        text = path.read_text(encoding="utf-8").replace("status: doing", "status: todo")
        path.write_text(text + "- 2026-11-09T13:30+09:00 w001 carry\n", encoding="utf-8", newline="\n")
        page = with_added(built(root, "--at", make_branches.AT), script=KEPT + OTHERS)
        row = "?click=[data-chip='carried']&click=[data-go='i:K01x']"
        self.assertEqual(stat(opened(page))["others"], "K01x+K09x")
        for query, at in ((row, "K01x"), (row + "#K02x", "K01x"), ("?click=[data-chip='carried']" + "#K02x", "K02x")):
            with self.subTest(query):
                found = stat(opened(page, query))
                self.assertNotIn("error", found)
                self.assertEqual((found["at"], found["hash"], found.get("went", "")), (at, "#" + at, "i:K01x" if "data-go" in query else ""))
        back = with_added(built(root, "--at", make_branches.AT), script=KEPT + "setTimeout(()=>history.back(),600);")
        found = stat(opened(back, row))
        self.assertEqual((found["at"], found["hash"]), ("", ""))

    def test_into_a_branch_what_stays_goes_to_its_new_place_and_the_screen_moves_with_it(self) -> None:
        """K04x is 1 box. A click opens only it: the boxes and frames that were on the screen and still are go to their new
        places, the new ones come in, and the screen goes to its new place and zoom, all in the same 200 ms.

        24 stay: the frame of the step, K04x, the 7 branches beside it that were 1 box already (frame and box), and the 1
        box of the others (frame and box). Negative controls: no movement with ?anim=0, and none on a computer that is
        set to show less movement. What is on the screen at the end is the same with and without it.
        """
        into = ("{const before=new Set([...boxes.keys(),...[...frames.values()].map(f=>f.key)]);"
                "press(root.querySelector(\".foldbox[data-key='fold:K04x']\"));"
                "const now=[...boxes.values(),...frames.values()], on=q=>q.el.style.transition.includes('transform');"
                "Object.assign($('stat').dataset,{moving:now.filter(on).length+' of '+now.length,stayed:now.filter(q=>before.has(q.key)).length,"
                "how:frames.get('K04x').el.style.transition,screen:world.style.transition||'none'});"
                "setTimeout(()=>{$('stat').dataset.after=world.style.transition||'none';},400);}")
        page = with_added(self.pages["30"], script=later(into), head=USUAL_MOVEMENT)
        dom = opened(page)
        found = stat(dom)
        self.assertNotIn("error", found)
        moving, of = (int(v) for v in found["moving"].split(" of "))
        self.assertEqual((found["at"], found["cam"], moving, of, found["glide-ms"]), ("K04x", "all", 62, 62, "200"))
        self.assertEqual((found["stayed"], found["glide-kept"]), ("24", "24"))
        self.assertGreaterEqual(int(found["glided"]), of - 24)                       # every new one, and those that are in another place
        self.assertRegex(found["how"], r"^transform 200ms cubic-bezier.*, opacity 200ms")
        self.assertRegex(found["screen"], r"^transform 200ms cubic-bezier")          # the screen moves in the same time
        self.assertEqual(found["after"], "none")
        styles = re.findall(r'<div class="(?:box|frame)[^"]*"[^>]* style="([^"]*)"', dom)
        self.assertEqual(len(styles), of)
        self.assertFalse([s for s in styles if "transition" in s or "transform" in s or "opacity" in s])    # nothing of the movement is left
        world = re.search(r'<div class="world" id="world" style="([^"]*)"', dom).group(1)
        self.assertEqual(("transition" in world, "opacity" in world, "transform" in world), (False, False, True))
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        end = ("at", "boxes", "shown", "beside", "world-w", "world-h", "zoom", "pan")
        longer = stat(opened(page, "?ms=350"))
        self.assertEqual((longer["glide-ms"], longer["how"][:15], longer["screen"][:15]), ("350", "transform 350ms", "transform 350ms"))
        for control, head, query in (("?anim=0", USUAL_MOVEMENT, "?anim=0"), ("less movement", LESS_MOVEMENT, "")):
            still = stat(opened(with_added(self.pages["30"], script=later(into), head=head), query))
            self.assertEqual((still["moving"], still["how"], still["screen"], still.get("glided"), [still[key] for key in end]),
                             (f"0 of {of}", "", "none", None, [found[key] for key in end]), control)

    def test_back_out_of_a_branch_the_screen_is_where_it_was_before(self) -> None:
        """The diagram is zoomed to 100% and moved. Then it goes into K04x, where all of that branch is on the screen, and
        back out to the goal: the zoom and the place are those from before, not all of the diagram.

        The same after 2 branches deep and out 1 at a time, after another branch beside K04x, and with "back" in the
        browser. Negative controls: out to a frame that the diagram did not show before (the step) and after "back to
        the automatic layout", all of the diagram is on the screen, as when the page is loaded there.
        """
        page = with_added(self.pages["30"], script=KEPT)
        moved, into, out = "?zoom=1&drag=bg,-180,-120", "&click=" + ".foldbox[data-key='fold:K04x']", "&click=" + ".crumb button[data-up='']"
        place = lambda found: (found["at"], found["zoom"], found["pan"])                                     # noqa: E731
        usual, before, inside, after = (stat(opened(page, query)) for query in ("", moved, moved + into, moved + into + out))
        self.assertEqual((place(before), inside.get("error")), (("", "1.00", "-2335,-1192"), None))
        self.assertEqual((place(inside), inside["cam"]), (("K04x", "0.51", "157,97"), "all"))
        self.assertEqual((place(after), after["cam"], after["boxes"]), (place(before), "back", "83"))
        self.assertEqual(place(usual), ("", "0.22", "24,81"))
        # 2 deep: inside K04x the screen is zoomed in, then the diagram goes into K04x4, which is 1 box there
        closer, deeper = into + "&click=[data-act='in']", "&click=" + ".foldbox[data-key='fold:K04x4']"
        to_k04x = "&click=" + ".crumb button[data-up='K04x']"
        first, second, up_1, up_2 = (stat(opened(page, moved + closer + rest)) for rest in ("", deeper, deeper + to_k04x, deeper + to_k04x + out))
        self.assertEqual((place(first), second["at"], second["cam"]), (("K04x", "0.64", "39,21"), "K04x4", "all"))
        self.assertEqual((place(up_1), up_1["cam"]), (place(first), "back"))
        self.assertEqual((place(up_2), up_2["cam"]), (place(before), "back"))
        # to the branch beside it, and out from there
        beside = stat(opened(page, moved + into + "&click=" + ".foldbox[data-key='fold:K06x']" + out))
        self.assertEqual((place(beside), beside["cam"]), (place(before), "back"))
        # the step was not shown before K04x: nothing is kept for it
        step, loaded = stat(opened(page, moved + into + "&click=" + ".crumb button[data-up='S3']")), stat(opened(page, "#S3"))
        self.assertEqual((place(step), step["cam"]), (place(loaded), "all"))
        again = stat(opened(page, moved + into + "&click=[data-act='reset']" + out))
        self.assertEqual((place(again), again["cam"]), (place(usual), "all"))
        without = stat(opened(page, moved + into + out + "&anim=0"))                  # the same without movement
        self.assertEqual((place(without), without["cam"]), (place(before), "back"))
        back = with_added(self.pages["30"], script=KEPT + "setTimeout(()=>history.back(),600);")     # written over `page`: the last one
        found = stat(opened(back, moved + into))
        self.assertEqual((place(found), found["cam"], found["hash"]), (place(before), "back", ""))

    def test_what_is_kept_of_the_screen_is_for_the_frames_above_the_branch_only(self) -> None:
        """Out to K04x from K04x1: the screen is where it was in K04x. After another branch (K06x) in between, it is not:
        K04x is not above K06x, so what was kept for it is given up, and all of the diagram is on the screen.

        A row of a list that leads out of a branch: the screen is where it was, when the box of the row is on it there.
        """
        trip = ("{const d=$('stat').dataset, to=(...ids)=>{ids.forEach(id=>drill(id));return d.cam;};"
                "to('K04x');zoomAt(vp.clientWidth/2,vp.clientHeight/2,1);const was=[z,tx,ty].join();"
                "d.straight=to('K04x1','K04x')+' '+([z,tx,ty].join()===was);"
                "zoomAt(vp.clientWidth/2,vp.clientHeight/2,1);d.around=to('K04x1','K06x','K04x1','K04x')+' '+([z,tx,ty].join()===was);}")
        found = stat(opened(with_added(self.pages["30"], script=sooner(trip))))
        self.assertNotIn("error", found)
        self.assertEqual((found["straight"], found["around"], found["at"]), ("back true", "all false", "K04x"))
        row = ("{const a=boxes.get('ses:a0');z=1;tx=Math.round(vp.clientWidth/2-a.x-a.w/2);ty=over()+120-a.y;view();const was=[z,tx,ty].join();"
               "drill('K05x');const inside=VR+' '+boxes.has('ses:a0');lead('s:a0','running');"
               "Object.assign($('stat').dataset,{inside,row:VR+' '+$('stat').dataset.cam+' '+([z,tx,ty].join()===was)});}")
        root = self.tmp / "16-row"
        make_branches.make(root, 16, around=True)
        found = stat(opened(with_added(built(root, "--at", make_branches.AT), script=sooner(row)), "#S3"))
        self.assertNotIn("error", found)
        self.assertEqual((found["inside"], found["row"], found["went"]), ("K05x false", "S3 back true", "s:a0"))

    def test_with_the_panel_open_what_is_kept_of_the_screen_is_where_it_was_without_the_panel(self) -> None:
        """The screen is at 100%. A list opens, and the page moves the screen so that the boxes of the list are beside it.
        Into K04x and back out: the screen is where it was before the list opened, not where the list put it.

        Inside the branch, with the list open, the diagram is beside the list. As the list closes there, all of the branch
        is on the screen, as when the page is loaded inside it. After the user moved the screen while the list was open,
        what is kept is where the user put it. The details of a box close as the diagram goes into a branch: the screen
        goes back first, and that is what is kept. After "back to the automatic layout" with a list open, all of the
        diagram is beside the list, and as the list closes it is where it is without a list.
        """
        trip = ("{" + HANDS + "const d=$('stat').dataset, out={}, usual=cam(), chip=()=>root.querySelector(\"[data-chip='ask']\").click();"
                "zoomAt(vp.clientWidth/2,vp.clientHeight/2,1);const home={tx,ty,z}, before=cam(), start=()=>{esc();drill('');({tx,ty,z}=home);view();};"
                "chip();const listed=cam();drill('K04x');const beside=cam();drill('');"
                "out['out of a branch, with a list open']=[listed!==before,d.cam,cam()===before,d.room].join(' ');"
                "shut();out['and the list closes']=[d.room,cam()===before].join(' ');"
                "start();chip();drill('K04x');shut();const whole=cam();fit();"
                "out['the list closes inside the branch']=[beside,whole,d.room,cam()===whole].join(' ');"
                "drill('');out['and out of the branch']=[d.cam,cam()===before].join(' ');"
                "start();chip();wheel({deltaY:90});const put=cam();drill('K04x');drill('');"
                "out['the user moved the screen']=[put!==listed,d.cam,cam()===put].join(' ');shut();out['and the list closes there']=[d.room,cam()===put].join(' ');"
                "start();const b=[...boxes.values()].find(q=>q.kind==='card'||q.kind==='ses');tx=vp.clientWidth-80-(b.x+b.w);ty=over()+80-b.y;view();"
                "const far=cam();press(b.el);const aside=d.aside>0;drill('K04x');const closed=[String(panelKind),d.room].join(' ');drill('');"
                "out['the details of a box']=[aside,closed,d.cam,cam()===far].join(' ');"
                "start();chip();tool('reset').click();const fitted=cam();shut();out['back to the automatic layout']=[fitted!==usual,d.room,cam()===usual].join(' ');"
                "d.trip=JSON.stringify(out);}")
        found = stat(opened(with_added(self.pages["30"], script=sooner(trip)), "?anim=0"))
        self.assertNotIn("error", found)
        self.assertEqual(json.loads(found["trip"]), {
            "out of a branch, with a list open": "true back true open", "and the list closes": "back true",
            "the list closes inside the branch": "0.438,24,97 0.515,157,97 back true",       # as when it is loaded inside it: 51%, at 157,97
            "and out of the branch": "back true",
            "the user moved the screen": "true back true", "and the list closes there": "back true",
            "the details of a box": "true null back back true", "back to the automatic layout": "true back true"})

    def test_the_13_items_that_wait_are_read_with_next_and_back_finds_each_row_at_once(self) -> None:
        """The page is 1,273 x 752. The 13 items have 8 alternatives each: each row lists them in 2 lines, and the
        first 3 rows are all in the panel as the list opens (2 rows when the list was not cut). Back from
        the alternatives of each row: the list has moved so that all of the row is in the panel, and only that row is
        marked. The rows that were all in the panel are there without a move (negative control), the others with one,
        which puts the row in the middle of the panel (or the list as far down as it goes). From the first row, "next" 12
        times opens the 13 items in the order of the list, each box on the screen when the panel, which lies over the whole
        canvas, closes, and then "next" cannot be pressed."""
        walk = ("{" + HANDS + "const d=$('stat').dataset, p=$('docs'), refs=CHIPS.get('ask'), out={},"
                "chip=()=>root.querySelector(\"[data-chip='ask']\").click(), row=r=>p.querySelector(`[data-go='${r}']`).click();"
                "esc();chip();{const P=p.getBoundingClientRect();out.fit=[...p.querySelectorAll('li[data-go]')]"
                ".filter(e=>e.getBoundingClientRect().bottom<=P.bottom).length;}"
                "out.back=refs.map(r=>{esc();chip();row(r);p.querySelector('[data-back]').click();"
                "const P=p.getBoundingClientRect(), R=p.querySelector(`li[data-go='${r}']`).getBoundingClientRect();"
                "return [Math.round(p.scrollTop),R.top>=P.top&&R.bottom<=P.bottom,[...p.querySelectorAll('li.came')].map(e=>e.dataset.go).join('+')===r,"
                "Math.abs(R.top-P.top-(p.clientHeight-R.height)/2)<=1||p.scrollTop>=p.scrollHeight-p.clientHeight-1];});"
                "const beside_=()=>{const q=spot(inPanel()), W=panelKind==='compare'?vp.clientWidth:beside();return !!q&&q.x*z+tx>=0&&(q.x+q.w)*z+tx<=W+1;};"
                "esc();chip();row(refs[0]);const went=[inPanel()], seen=[beside_()];"
                "for(let i=1;i<refs.length;i++){p.querySelector(\"[data-step='1']\").click();went.push(inPanel());seen.push(beside_());}"
                "Object.assign(out,{refs,went,seen,last:p.querySelector(\"[data-step='1']\").disabled,at:p.querySelector('.bk .nav span').textContent});"
                "d.walk=JSON.stringify(out);}")
        found = stat(opened(with_added(self.pages["30"], script=later(walk)), "?anim=0", WIDE_SCREEN))
        self.assertNotIn("error", found)
        out = json.loads(found["walk"])
        self.assertEqual(len(out["refs"]), 13)
        self.assertEqual([seen and marked for _, seen, marked, _ in out["back"]], [True] * 13)
        self.assertEqual(out["fit"], 3)
        self.assertEqual([middle for top, _, _, middle in out["back"] if top > 0], [True] * 10)
        tops = [top for top, _, _, _ in out["back"]]
        self.assertEqual(tops[:3], [0] * 3)
        self.assertTrue(all(top > 0 for top in tops[3:]), tops)
        self.assertEqual(tops, sorted(tops))
        self.assertEqual((out["went"], out["seen"], out["last"], out["at"]), (out["refs"], [True] * 13, True, "13 / 13"))

    def test_a_row_in_more_lines_that_has_no_arrow_has_no_dotted_line(self) -> None:
        """No session belongs to the step itself here: the 10 branches fork from nothing and join nothing."""
        found = stat(opened(with_added(self.pages["10"], script=LINES)))
        lines = dict(row.split(":") for row in found["lines"].split())
        self.assertEqual((lines["goal"], len(lines["S3"].split("+")) > 1, found["arounds"], found["around-ids"]), ("4", True, "0", ""))
        self.assertEqual(set(gap for row in found["line-gaps"].split() for gap in row.split(":")[1].split(",")), {"40"})


@unittest.skipUnless(BROWSER, NO_BROWSER)
class PageOfALongRow(unittest.TestCase):
    """Made-up records in which 1 session is followed by branches side by side, and a later session (tests/make_wide.py).

    12 branches go on in a second line, and the row has 1 arrow in and 1 arrow out, at the dotted line around it. No arrow
    is over a box. Positive control: the same page with every row in 1 line (?wrap=0) has an arrow for each branch, and 2
    arrows over boxes. Negative control: 3 branches stay in 1 line, with their arrows as they are without lines.
    """
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="branchrail-wide-")).resolve()
        cls.addClassCleanup(remove_tree, cls.tmp)
        cls.pages: dict[int, Path] = {}
        for branches in (3, 4, 5, 12):
            root = cls.tmp / str(branches)
            make_wide.make(root, branches)
            cls.pages[branches] = built(root, "--at", make_wide.AT)

    def test_a_long_row_goes_on_in_the_next_line_and_has_1_arrow_in_and_1_out(self) -> None:
        page = with_added(self.pages[12], script=SHAPE + LINES)
        dom = opened(page, OLD)          # the boxes of W beside its sessions make S3 2 lines
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        self.assertEqual(counts(dom, ("boxes", "frames", "arrows", "arounds", "world-w", "world-h")),
                         {"boxes": 42, "frames": 19, "arrows": 9, "arounds": 1, "world-w": 3412, "world-h": 1514})
        # the steps stay in 1 line, the 3 branches of the step are not wide enough for 2, the 12 are 6 and 6, 40 apart
        self.assertEqual((found["lines"], found["line-gaps"]), ("goal:4 S3:3 W:6+6", "W:40"))
        edges = shape(dom)["edges"]
        self.assertEqual([edge for edge in edges if edge[2] in ("fork", "merge") and "ses:検索" in edge[0] + edge[1]],
                         [["ses:検索01", "around:W:1", "fork", ""], ["around:W:1", "ses:検索99", "merge", ""]])
        self.assertEqual([edge for edge in edges if re.search(r"frame:B\d\d", edge[0] + edge[1])], [])
        self.assertEqual((found["around-ids"], found["arounds-fit"], found["around-ends"], found["around-clear"]),
                         ("fork:13 merge:13", "true", "true", "true"))
        self.assertEqual(canvas(dom).count('<div class="around"'), 1)
        # the window does not decide the lines: the places are the same in another one
        other = stat(opened(page, OLD, size=(1920, 1080)))
        self.assertEqual([other[name] for name in ("lines", "world-w", "world-h", "around-at")],
                         [found[name] for name in ("lines", "world-w", "world-h", "around-at")])
        flat = opened(page, OLD + "&wrap=0")
        self.assertEqual(counts(flat, ("over", "arrows", "arounds", "world-w", "world-h")),
                         {"over": 0, "arrows": 31, "arounds": 0, "world-w": 5164, "world-h": 1118})
        self.assertEqual((stat(flat)["lines"], canvas(flat).count('<div class="around"')), ("goal:4 S3:3 W:12", 0))
        self.assertEqual(sum(1 for edge in shape(flat)["edges"] if edge[2] in ("fork", "merge") and re.search(r"frame:B\d\d", edge[0] + edge[1])), 24)

    def test_a_row_that_fits_in_1_line_has_an_arrow_for_each_branch(self) -> None:
        """3 branches: the page is the one without lines. 5 are the fewest that go on in a second line here: 3 and 2."""
        page = with_added(self.pages[3], script=SHAPE + LINES)
        dom, flat = opened(page), opened(page, "?wrap=0")
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual((found["lines"], found["arounds"], found["line-gaps"]), ("goal:4 S3:3 W:3", "0", ""))
        self.assertEqual(sorted(edge[1] for edge in shape(dom)["edges"] if edge[0] == "ses:検索01" and edge[2] == "fork"),
                         ["frame:B01", "frame:B02", "frame:B03"])
        self.assertEqual(sorted(edge[0] for edge in shape(dom)["edges"] if edge[1] == "ses:検索99" and edge[2] == "merge"),
                         ["frame:B01", "frame:B02", "frame:B03"])
        self.assertEqual(shape(dom), shape(flat))
        names = ("arrows", "boxes", "frames", "world-w", "world-h", *MUST_BE_0)
        self.assertEqual(counts(dom, names), counts(flat, names))
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        four, five = (opened(with_added(self.pages[branches], script=LINES)) for branches in (4, 5))
        self.assertEqual((stat(four)["lines"], stat(four)["arounds"], stat(four)["line-gaps"]), ("goal:4 S3:3 W:4", "0", ""))
        self.assertEqual((stat(five)["lines"], stat(five)["arounds"], stat(five)["line-gaps"]), ("goal:4 S3:3 W:3+2", "1", "W:40"))
        self.assertEqual((counts(four), counts(five)), (dict.fromkeys(MUST_BE_0, 0), dict.fromkeys(MUST_BE_0, 0)))

    def test_the_dotted_line_follows_a_frame_of_its_row_that_is_dragged(self) -> None:
        """B07 is the first frame of the second line: dragged to the left and down, the dotted line is around it where it is now."""
        page = with_added(self.pages[12], script=LINES + later(LINES.replace("aroundsFit", "fitsAfter").replace("aroundAt", "atAfter")))
        dom = opened(page, "?drag=frame:B07,-90,60")
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual((found["arounds"], found["arounds-fit"], found["fits-after"]), ("1", "true", "true"))
        before, after = ([int(v) for v in found[name].split(",")] for name in ("around-at", "at-after"))
        self.assertTrue(after[0] < before[0] and after[2] > before[2] and after[3] > before[3] and after[1] == before[1], (before, after))
        self.assertEqual(canvas(dom).count('<div class="around"'), 1)

    def test_a_branch_of_the_row_leaves_the_arrows_of_the_row_and_the_dotted_line_bright(self) -> None:
        """B08 is in the second line. A session of another branch has an arrow that is not of the row: the dotted line is not bright then."""
        dom = opened(self.pages[12], "?click=" + quote(".fhead[data-ref='i:B08']"))
        self.assertNotIn("error", stat(dom))
        self.assertEqual((canvas(dom).count('<div class="around on"'), len(re.findall(r'class="edge (?:fork|merge) +on"', dom))), (1, 2))
        other = opened(self.pages[12], "?click=" + quote(".box[data-key='ses:画面01']"))
        self.assertRegex(other, r'<div class="hr[^"]* focus[^"]*" id="hr"')         # the session is chosen: the others are dim
        self.assertEqual((canvas(other).count('<div class="around on"'), canvas(other).count('<div class="around"'),
                          len(re.findall(r'class="edge (?:fork|merge) +on"', other)), len(re.findall(r'class="edge work +on"', other))),
                         (0, 1, 0, 1))

    def test_a_branch_and_a_box_in_a_later_line_are_reached_as_in_the_first(self) -> None:
        """B11 is finished, so it is 1 box, in the second line: a click opens only it, and the 11 branches beside it are 1 box each.

        B10 waits for a decision, in the second line: its row in the list brings its frame to where it can be read.
        """
        page = with_added(self.pages[12], script=KEPT + SEEN + INSIDE + LINES, head=USUAL_MOVEMENT)
        dom = opened(page, "?click=" + quote(".foldbox[data-key='fold:B11']"))
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual(found["lines"].split()[-1], "W:6+6")
        self.assertEqual((found["at"], found["hash"], found["cam"], found["boxes"], found["shown"], found["beside"]),
                         ("B11", "#B11", "all", "13", "2", "11"))
        view = json.loads(found["view"])
        self.assertEqual((view["up"], view["row"]), (["S3", "W"], [f"B{n:02d}" for n in range(1, 13)]))     # in their order, B11 among them
        self.assertIn('<button data-up="W">検索の質</button> › <b>文書を短く切るで探す</b></div>', canvas(dom))
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        row = opened(page, "?click=" + quote("[data-chip='ask']") + "&click=" + quote("[data-go='i:B10']"))
        found = stat(row)
        self.assertEqual((found["at"], found["went"], found["seen"]), ("", "i:B10", "true"))
        self.assertTrue(float(stat(opened(page))["zoom"]) < 0.8 <= float(found["now"]), found["now"])     # zoomed in, to be read
        self.assertRegex(row, r'<div class="fhead self" data-ref="i:B10">')
        self.assertEqual(counts(row), dict.fromkeys(MUST_BE_0, 0))


@unittest.skipUnless(BROWSER, NO_BROWSER)
class PageOfManyItems(unittest.TestCase):
    """Made-up records in which 1 branch has many unfinished items, and arrows that end at them (tests/make_tall.py).

    The sessions of T are higher than 720: its boxes are on the left of them (the tests that name
    `beside`). The other tests open the page with ?side=0, where they are below the sessions, as in C.

    The boxes below the sessions of a frame go on in lines when 1 column of them is higher than 720: 12 items are 2
    columns, 30 are 3 (14 of them are shown, with the 1 box of the others and the 1 box of the finished ones). The arrows of
    those boxes end at the dotted line around them. Positive control: the same page with ?wrap=0 has them in 1 column, with
    an arrow for each box, as the page was before. Negative control: 5 and 8 items stay in 1 column, and the page is the
    one that ?wrap=0 gives.
    """
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="branchrail-tall-")).resolve()
        cls.addClassCleanup(remove_tree, cls.tmp)
        cls.pages: dict[int, Path] = {}
        for items in (5, 8, 12, 16, 30):
            root = cls.tmp / str(items)
            make_tall.make(root, items)
            cls.pages[items] = built(root, "--at", make_tall.AT)
        cls.early: dict[int, Path] = {}         # with T-00, carried over by the first session
        for items in (5, 12):
            root = cls.tmp / f"early-{items}"
            make_tall.make(root, items, early=True)
            cls.early[items] = built(root, "--at", make_tall.AT)

    @staticmethod
    def by_frame(text: str) -> dict[str, str]:
        return dict(row.split(":") for row in text.split())

    def test_few_boxes_below_the_sessions_stay_in_1_column(self) -> None:
        """5 and 8 items, with the 1 box of the finished ones: 1 column is not higher than 720. The page is the one of ?wrap=0."""
        for items, size in ((5, (2244, 1933)), (8, (2244, 2159))):
            with self.subTest(items):
                page = with_added(self.pages[items], script=SHAPE + CELLS)
                dom, flat = opened(page, OLD), opened(page, OLD + "&wrap=0")
                found = stat(dom)
                self.assertNotIn("error", found)
                lines, gaps, high = (self.by_frame(found[name]) for name in ("cells", "cell-gaps", "cells-high"))
                self.assertEqual((lines["T"], lines["C"]), ("+".join(["1"] * (items + 1)), "+".join(["1"] * items)))
                self.assertEqual((gaps["T"], gaps["C"], found["cells-placed"], found["arounds"]), (",12", ",12", "true", "0"))
                self.assertLessEqual(max(int(high["T"]), int(high["C"])), 720)
                self.assertEqual(shape(dom), shape(flat))
                names = ("arrows", "boxes", "frames", "world-w", "world-h", *MUST_BE_0)
                self.assertEqual(counts(dom, names), counts(flat, names))
                self.assertEqual((int(found["world-w"]), int(found["world-h"])), size)
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_many_boxes_below_the_sessions_go_on_in_lines(self) -> None:
        """The branch T has the items, the 1 box of the finished ones, and from 16 items on the 1 box of the others. C has items only.

        The columns are 32 apart and the lines 28, in the order of the boxes, and not higher than 720. With ?wrap=0 they are
        1 column, 12 apart and higher than 720, and the diagram is as large as it was before the lines.
        """
        for items, t_lines, c_lines, high, size, flat_size in (
                (12, "2+2+2+2+2+2+1", "2+2+2+2+2+2", ("615", "558"), (2480, 2136), (2244, 2454)),
                (16, "2+2+2+2+2+2+2+2", "2+2+2+2+2+2+2+1", ("700", "719"), (2480, 2221), (2244, 2633)),
                (30, "3+3+3+3+3+1", "3+3+3+3+3", ("549", "473"), (2840, 2070), (2244, 2671))):
            with self.subTest(items):
                page = with_added(self.pages[items], script=CELLS)
                dom = opened(page, OLD)
                found = stat(dom)
                self.assertNotIn("error", found)
                lines, gaps, heights = (self.by_frame(found[name]) for name in ("cells", "cell-gaps", "cells-high"))
                self.assertEqual((lines["T"], lines["C"]), (t_lines, c_lines))
                self.assertEqual((gaps["T"], gaps["C"], found["cells-placed"]), ("32,28", "32,28", "true"))
                self.assertEqual((heights["T"], heights["C"]), high)
                self.assertEqual((lines["A"], gaps["A"]), ("1+1", ",12"))                      # a frame with 2 boxes is as it was
                self.assertEqual((int(found["world-w"]), int(found["world-h"])), size)
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
                # the window does not decide the lines: the places are the same in another one
                other = stat(opened(page, OLD, size=(1920, 1080)))
                self.assertEqual([other[name] for name in ("cells", "world-w", "world-h", "cell-arounds-at")],
                                 [found[name] for name in ("cells", "world-w", "world-h", "cell-arounds-at")])
                flat = opened(page, OLD + "&wrap=0")
                was = stat(flat)
                lines, gaps, heights = (self.by_frame(was[name]) for name in ("cells", "cell-gaps", "cells-high"))
                self.assertEqual((set(lines["T"].split("+")), set(lines["C"].split("+")), gaps["T"], gaps["C"], was["cells-placed"]),
                                 ({"1"}, {"1"}, ",12", ",12", "true"))
                self.assertGreater(min(int(heights["T"]), int(heights["C"])), 720)
                self.assertEqual((int(was["world-w"]), int(was["world-h"]), was["arounds"]), (*flat_size, "0"))
                self.assertEqual(counts(flat), dict.fromkeys(MUST_BE_0, 0))

    def test_the_arrows_of_boxes_in_lines_end_at_the_dotted_line_around_them(self) -> None:
        """30 items. The session in progress works on 5 of the boxes of T, 4 were carried over, 1 waits for a branch.

        In 1 column (?wrap=0), each of those boxes has its arrow, and 9 arrows are between 2 boxes of the same column. In
        lines, there is 1 arrow of each kind from each box to the dotted line, and none between 2 boxes inside it. The boxes
        of C have arrows between each other only: they have no arrow in lines, and no dotted line.
        """
        page = with_added(self.pages[30], script=SHAPE + CELLS)
        dom, flat = opened(page, OLD), opened(page, OLD + "&wrap=0")
        found = stat(dom)
        self.assertNotIn("error", found)
        below = lambda end: bool(re.fullmatch(r"(item:[TC]-\d\d|rest:[TC]|pile:[TC])", end))                    # noqa: E731
        edges, flat_edges = shape(dom)["edges"], shape(flat)["edges"]
        self.assertEqual([edge for edge in edges if "around:" in edge[0] + edge[1]],
                         [["ses:検索09", "around:T:col", "work", ""], ["ses:検索08", "around:T:col", "carry", ""],
                          ["frame:TD", "around:T:col", "dep", ""]])
        self.assertEqual([edge for edge in edges if below(edge[0]) or below(edge[1])], [])
        self.assertEqual((found["cell-arrows"], found["cell-arounds-fit"], found["cell-ends"]), ("work:6 carry:5 dep:2", "true", "true"))
        self.assertEqual(counts(dom, ("arrows", "cross", "arounds", *MUST_BE_0)),
                         {"arrows": 16, "cross": 0, "arounds": 1, **dict.fromkeys(MUST_BE_0, 0)})
        self.assertEqual(canvas(dom).count('<div class="around"'), 1)
        self.assertEqual([sum(1 for edge in flat_edges if edge[0] == start and below(edge[1]))
                          for start in ("ses:検索09", "ses:検索08", "frame:TD")], [5, 4, 1])
        self.assertEqual(sum(1 for edge in flat_edges if below(edge[0]) and below(edge[1])), 9)
        self.assertEqual(counts(flat, ("arrows", "cross", "arounds", *MUST_BE_0)),
                         {"arrows": 32, "cross": 0, "arounds": 0, **dict.fromkeys(MUST_BE_0, 0)})
        self.assertEqual((stat(flat)["cell-arrows"], canvas(flat).count('<div class="around"')), ("", 0))
        others = [edge for edge in edges if "around:" not in edge[0] + edge[1]]
        self.assertEqual(others, [edge for edge in flat_edges if not below(edge[0]) and not below(edge[1])])
        # an item of a branch waits for a box in lines: that arrow starts at the dotted line
        root = self.tmp / "30-out"
        make_tall.make(root, 30)
        path = root / "branchrail" / "items" / "TD-1.md"
        path.write_text(path.read_text(encoding="utf-8").replace("after: []", 'after: ["[[T-02]]"]'), encoding="utf-8", newline="\n")
        out = opened(with_added(built(root, "--at", make_tall.AT), script=SHAPE + CELLS))
        found = stat(out)
        self.assertNotIn("error", found)
        self.assertEqual([edge for edge in shape(out)["edges"] if edge[0].startswith("around:")], [["around:T:col", "item:TD-1", "dep", ""]])
        self.assertEqual([edge for edge in shape(out)["edges"] if below(edge[0]) or below(edge[1])], [])
        self.assertEqual((found["cell-arrows"], found["cell-arounds-fit"], found["cell-ends"], found["arounds"]),
                         ("work:6 carry:5 dep:2 dep:2", "true", "true", "1"))
        self.assertEqual(counts(out), dict.fromkeys(MUST_BE_0, 0))

    def test_opening_a_box_of_items_moves_no_box_to_another_line(self) -> None:
        """12 items in 2 columns. With the 3 finished items shown, the boxes are higher than 720, and stay in 2 columns.

        The line of the box that is open is higher, and the dotted line is around the boxes as they are now. The same
        with the 1 box of the other items (16 items, and 30 items, where a line below it moves down), and with a box that
        is open when the diagram is drawn (30 items): the row of an item that is among the others opens their box.
        """
        page = with_added(self.pages[12], script=later(CELLS))
        closed = stat(opened(page, OLD))
        dom = opened(page, OLD + "&click=" + quote(".box[data-key='pile:T'] .pilebtn"))
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertRegex(canvas(dom), r'data-key="pile:T"[^>]*><div class="pilebtn"[^>]*>完了 3（クリックで折りたたむ）</div><div class="piled">')
        self.assertEqual((closed["cells"], self.by_frame(closed["cells-high"])["T"]), (found["cells"], "615"))
        self.assertEqual((self.by_frame(found["cells"])["T"], self.by_frame(found["cells-high"])["T"]), ("2+2+2+2+2+2+1", "778"))
        self.assertEqual((found["world-w"], closed["world-w"], found["world-h"], closed["world-h"]), ("2480", "2480", "2299", "2136"))
        self.assertEqual((found["cells-placed"], found["cell-arounds-fit"], found["cell-ends"], self.by_frame(found["cell-gaps"])["T"]),
                         ("true", "true", "true", "32,28"))
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))
        for name, items, frame, query, others, lines, high, width in (
                ("clicked", 16, "T", "&click=" + quote(".box[data-key='rest:T'] .pilebtn"), 2, "2+2+2+2+2+2+2+2", "700", "2480"),
                ("clicked, 1 below 720", 16, "C", "&click=" + quote(".box[data-key='rest:C'] .pilebtn"), 2, "2+2+2+2+2+2+2+1", "719", "2480"),
                ("clicked, with a line below", 30, "T", "&click=" + quote(".box[data-key='rest:T'] .pilebtn"), 16, "3+3+3+3+3+1", "549", "2840"),
                ("opened by a row", 30, "T", "&click=" + quote("[data-chip='ready']") + "&click=" + quote("[data-go='i:T-14']"), 16,
                 "3+3+3+3+3+1", "549", "2840")):
            with self.subTest(name):
                page = with_added(self.pages[items], script=later(CELLS))
                closed, dom = stat(opened(page, OLD)), opened(page, OLD + query)
                found = stat(dom)
                self.assertNotIn("error", found)
                self.assertRegex(canvas(dom), rf'data-key="rest:{frame}"[^>]*><div class="pilebtn"[^>]*>ほか {others} 件の項目（クリックで折りたたむ）'
                                              r'</div><div class="piled">')
                self.assertEqual((closed["cells"], self.by_frame(closed["cells-high"])[frame]), (found["cells"], high))
                self.assertEqual((self.by_frame(found["cells"])[frame], found["world-w"], found["cells-placed"], found["cell-arounds-fit"]),
                                 (lines, width, "true", "true"))
                self.assertEqual(self.by_frame(found["cell-gaps"])[frame], "32,28")           # the line below is 28 below the open box
                self.assertGreater(int(self.by_frame(found["cells-high"])[frame]), 720)
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_beside_the_boxes_are_on_the_left_of_sessions_higher_than_720(self) -> None:
        """The sessions of T are higher than 720: its boxes are on the left of them, in as few columns as keep
        them within the height of the sessions (1 column up to 12 items, 2 from 16), and the diagram is as high as the
        sessions. C has no session: its boxes stay below, as with ?side=0. Positive control: ?side=0 gives the page as it
        was, higher. Negative control: with ?wrap=0 the 16 and 30 items are 1 column, higher than the sessions, and the frame
        is higher too: nothing overlaps."""
        for items, t_lines, width, old_height in ((5, "+".join(["1"] * 6), 2496, 1933), (8, "+".join(["1"] * 9), 2496, 2159),
                                                  (12, "+".join(["1"] * 13), 2732, 2136), (16, "+".join(["2"] * 8), 2968, 2221),
                                                  (30, "+".join(["2"] * 8), 3204, 2070)):
            with self.subTest(items):
                page = with_added(self.pages[items], script=SHAPE + CELLS + BESIDE)
                dom, old = opened(page), opened(page, OLD)
                found, was = stat(dom), stat(old)
                self.assertNotIn("error", found)
                self.assertEqual((self.by_frame(found["cells"])["T"], self.by_frame(found["cells"])["C"]),
                                 (t_lines, self.by_frame(was["cells"])["C"]))
                self.assertEqual((int(found["world-w"]), int(found["world-h"]), int(was["world-h"])), (width, 1489, old_height))
                self.assertEqual(list(self.by_frame(found["side-at"])), ["T"])     # the sessions of the other frames are low
                gap, _, _, top, bottom, cols = (int(v) for v in self.by_frame(found["side-at"])["T"].split(","))
                self.assertGreaterEqual(gap, 48)                            # SIDEGAP from the boxes to the sessions
                # the session in progress is the last of T, at its bottom: the boxes go as low as the sessions
                self.assertEqual((top > 0, bottom, cols), (True, 0, int(t_lines[0])))
                self.assertEqual((found["arounds"], found["cell-arounds-fit"], found["cell-ends"]), ("1", "true", "true"))
                self.assertEqual(counts(dom, ("cross", *MUST_BE_0)), dict.fromkeys(("cross", *MUST_BE_0), 0))
                self.assertEqual(was["side-at"], "")
        for items, height in ((16, 1505), (30, 1543)):
            with self.subTest(f"{items} in 1 column"):
                dom = opened(with_added(self.pages[items], script=CELLS + BESIDE), "?wrap=0")
                found = stat(dom)
                *_, bottom, cols = (int(v) for v in self.by_frame(found["side-at"])["T"].split(","))
                self.assertEqual((cols, bottom < 0, int(found["world-h"])), (1, True, height))
                self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_beside_the_arrows_end_at_the_dotted_line_from_the_side_of_the_sessions(self) -> None:
        """Of each kind, 1 arrow from the sessions to the dotted line around the boxes beside them: it
        leaves the session from its left side, where the boxes are, and none crosses another. No arrow is between 2 of the
        boxes. Positive control: with ?side=0, 5 and 8 items are 1 column below the sessions, an arrow for each box, and 1
        of them crosses another."""
        below = lambda end: bool(re.fullmatch(r"(item:T-\d\d|rest:T|pile:T)", end))                          # noqa: E731
        work, carry, dep = ["ses:検索09", "around:T:col", "work", ""], ["ses:検索08", "around:T:col", "carry", ""], \
            ["frame:TD", "around:T:col", "dep", ""]
        for items, ends, arrows, old_arrows, old_cross in ((5, [work, carry], "work:2 carry:2", 17, 1),
                                                          (8, [work, carry, dep], "work:3 carry:2 dep:2", 20, 1),
                                                          (30, [work, carry, dep], "work:6 carry:5 dep:2", 16, 0)):
            with self.subTest(items):
                page = with_added(self.pages[items], script=SHAPE + CELLS + BESIDE)
                dom, old = opened(page), opened(page, OLD)
                found = stat(dom)
                self.assertNotIn("error", found)
                edges = shape(dom)["edges"]
                self.assertEqual([edge for edge in edges if "around:" in edge[0] + edge[1]], ends)
                self.assertEqual([edge for edge in edges if below(edge[0]) or below(edge[1])], [])
                self.assertEqual(found["cell-arrows"], arrows)
                self.assertEqual(found["side-from"], " ".join(f"{e[0]}:left" for e in ends if e[0].startswith("ses:")))
                self.assertEqual(counts(dom, ("cross",)), {"cross": 0})
                self.assertEqual(counts(old, ("arrows", "cross")), {"arrows": old_arrows, "cross": old_cross})

    def test_beside_an_arrow_into_the_boxes_goes_between_them_and_the_sessions(self) -> None:
        """T-00 was carried over by 検索01, the first session of T, above the row of TB and TC, which join at
        検索04. The boxes of T are beside 検索09, below that row. Every arrow from a session into the dotted line around them
        leaves the left side of its session, goes up or down in the room between the dotted line and the sessions, and ends
        on the right side of the dotted line: none crosses another. Positive control: with ?gap=0 the arrow of 検索01 goes
        down beside the sessions, through the row, and crosses the arrow from TB into 検索04. The boxes, frames and arrows
        and the size of the diagram are the same. Negative control: with ?side=0 the boxes are below the sessions, and
        ?gap=0 changes no arrow (also for 30 items without T-00)."""
        for items, arrows in ((5, 19), (12, 19)):
            with self.subTest(items):
                page = with_added(self.early[items], script=SHAPE + later(GAPS))
                dom, before = opened(page), opened(page, "?gap=0")
                found, was = stat(dom), stat(before)
                self.assertNotIn("error", found)
                ways, old_ways = (dict(way.rsplit(":", 1) for way in f["gap-ways"].split()) for f in (found, was))
                self.assertEqual(sorted(ways), ["ses:検索01", "ses:検索08", "ses:検索09"])
                for session, way in ways.items():
                    start, right, left, end = way.split(",")
                    self.assertEqual((start, end), ("left", "in"), session)
                    self.assertTrue(0 < int(right) < SIDE_ROOM and int(left) > 0, (session, way))
                self.assertLess(int(old_ways["ses:検索01"].split(",")[2]), 0)      # beside the sessions
                self.assertEqual((found["crossed"], was["crossed"]), ("", "merge frame:TB ses:検索04 | carry ses:検索01 around:T:col"))
                self.assertEqual(counts(dom, ("arrows", "cross", *MUST_BE_0)), {"arrows": arrows, "cross": 0, **dict.fromkeys(MUST_BE_0, 0)})
                self.assertEqual(counts(before, ("arrows", "cross", *MUST_BE_0)), {"arrows": arrows, "cross": 1, **dict.fromkeys(MUST_BE_0, 0)})
                self.assertEqual(shape(dom), shape(before))
                self.assertEqual((found["world-w"], found["world-h"]), (was["world-w"], was["world-h"]))
                self.assertNotEqual(found["paths"], was["paths"])
        for name, source in (("5 with T-00", self.early[5]), ("30", self.pages[30])):
            with self.subTest(f"{name}, below the sessions"):
                page = with_added(source, script=later(GAPS))
                old, old_before = stat(opened(page, OLD)), stat(opened(page, OLD + "&gap=0"))
                self.assertEqual((old["gap-ways"], old["paths"]), ("", old_before["paths"]))
        # the arrows out of the dotted line are as they were: TD-1 (beside the boxes) and TB-2 (above them, in the row) wait
        # for T-02. Both leave the dotted line from its right side, where the sessions are
        root = self.tmp / "early-out"
        make_tall.make(root, 5, early=True)
        for name in ("TD-1", "TB-2"):
            path = root / "branchrail" / "items" / f"{name}.md"
            path.write_text(path.read_text(encoding="utf-8").replace("after: []", 'after: ["[[T-02]]"]'), encoding="utf-8", newline="\n")
        page = with_added(built(root, "--at", make_tall.AT), script=later(GAPS))
        out, out_before = (stat(opened(page, query)) for query in ("", "?gap=0"))
        ways = [[way for way in f["paths"].split(" | ") if way.startswith("around:T:col ")] for f in (out, out_before)]
        self.assertEqual((len(ways[0]), ways[0]), (2, ways[1]))
        self.assertEqual(sorted(out["gap-out"].split()), ["item:TB-2:right", "item:TD-1:right"])
        self.assertEqual(counts(opened(page), MUST_BE_0), dict.fromkeys(MUST_BE_0, 0))

    def test_the_lines_have_as_few_boxes_as_their_number_allows(self) -> None:
        """9 boxes, of which the 1st, the 4th and the 7th are high. In 3 columns they are higher than 720, and in 4 they are not.

        4 columns are 3 lines, of 4, 4 and 1 boxes: the 3 lines get 3 boxes each, and are higher than 720 then.
        """
        root = self.tmp / "even"
        make_tall.make(root, 0, even=True)
        dom = opened(with_added(built(root, "--at", make_tall.AT), script=CELLS))
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual((self.by_frame(found["cells"])["E"], self.by_frame(found["cell-gaps"])["E"], self.by_frame(found["cells-high"])["E"],
                          found["cells-placed"]), ("3+3+3", "32,28", "914", "true"))
        self.assertEqual(counts(dom), dict.fromkeys(MUST_BE_0, 0))

    def test_a_box_in_lines_leaves_its_arrow_and_the_dotted_line_bright(self) -> None:
        """T-25 is the last of the 5 boxes that the session in progress works on: the 1 arrow of the 5 and the dotted line stay bright.

        The 2 other arrows of the dotted line do not. T-02 has no arrow, and an earlier session has arrows that do not end
        at the dotted line: with one of them chosen, the dotted line is not bright.
        """
        dom = opened(self.pages[30], "?click=" + quote(".box[data-key='item:T-25']"))
        self.assertNotIn("error", stat(dom))
        self.assertRegex(dom, r'<div class="hr[^"]* focus[^"]*" id="hr"')
        self.assertEqual((canvas(dom).count('<div class="around on"'), len(re.findall(r'class="edge work +on"', dom)),
                          len(re.findall(r'class="edge (?:carry|dep) +on"', dom))), (1, 1, 0))
        for key, bright in (("item:T-02", False), ("ses:検索04", True)):
            with self.subTest(key):
                other = opened(self.pages[30], "?click=" + quote(f".box[data-key='{key}']"))
                self.assertRegex(other, r'<div class="hr[^"]* focus[^"]*" id="hr"')
                self.assertEqual((canvas(other).count('<div class="around on"'), canvas(other).count('<div class="around"'),
                                  bool(re.findall(r'class="edge \w+ +on"', other))), (0, 1, bright))

    def test_the_dotted_line_follows_a_box_in_lines_that_is_dragged(self) -> None:
        """T-01 is the first box of the first line: dragged to the left and up, the dotted line is around it where it is now."""
        page = with_added(self.pages[30], script=CELLS + later(CELLS.replace("cellAroundsFit", "fitsAfter").replace("cellAroundsAt", "atAfter")))
        dom = opened(page, "?drag=item:T-01,-90,-60")
        found = stat(dom)
        self.assertNotIn("error", found)
        self.assertEqual((found["arounds"], found["cell-arounds-fit"], found["fits-after"], found["moved"]), ("1", "true", "true", "1"))
        before, after = ([int(v) for v in found[name].split(",")] for name in ("cell-arounds-at", "at-after"))
        self.assertTrue(after[0] < before[0] and after[1] < before[1] and after[2] > before[2] and after[3] > before[3], (before, after))
        self.assertEqual(canvas(dom).count('<div class="around"'), 1)


if __name__ == "__main__":
    unittest.main()
