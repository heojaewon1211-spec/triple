"""python change.py <a copy of triple/appui>: the structure the 3.0 design needs; put app.css from here over the copy's own."""
import re,sys
d=sys.argv[1]
h=open(d+"/index.html",encoding="utf8").read(); j=open(d+"/app.js",encoding="utf8").read()
def sub(s,a,b,n=1):
    assert s.count(a)>=1,a[:60]; return s.replace(a,b) if n==0 else s.replace(a,b,n)
old=re.search(r'<symbol id="mark".*?</symbol>',h).group(0)
A='<path class="{c}" d="M23 20 L23 74 L41 57 Z"/>';B='<path class="{c}" d="M33 17 L78 50 L50 51 Z"/>';C='<path class="{c}" d="M47.19 66.67 A5.5 5.5 0 0 1 56.81 61.33 L66.81 79.33 A5.5 5.5 0 0 1 57.19 84.67 Z"/>'
mark='<symbol id="mark" viewBox="12 10 76 86"><g stroke-linejoin="round">'+A.format(c="p1")+B.format(c="p2")+C.format(c="p3")+'</g></symbol>\n  <symbol id="aura" viewBox="-28 -30 156 166"><g stroke-linejoin="round" fill="none">'+"".join(f'<g class="a{i}">'+"".join(x.format(c="") for x in (A,B,C))+"</g>" for i in (2,1))+'</g></symbol>'
h=sub(h,old,mark)
h=sub(h,'<symbol id="big"','<symbol id="dots" viewBox="0 0 24 24"><path d="M6 12h.01M12 12h.01M18 12h.01" stroke-width="3"/></symbol>\n  <symbol id="find-i" viewBox="0 0 24 24"><circle cx="11" cy="11" r="5.5"/><path d="M15.2 15.2L19 19"/></symbol>\n  <symbol id="big"')
h=sub(h,'<h1 id="hello">무엇을 해드릴까요?</h1>','<div id="greet"><h1 id="hello">무엇을 해드릴까요?</h1><svg class="mark"><use href="#mark"/></svg></div>')
h=sub(h,'<div id="orb"><svg class="mark"><use href="#mark"/></svg></div>','<div id="orb"><svg class="aura"><use href="#aura"/></svg><svg class="mark"><use href="#mark"/></svg></div>')
h=sub(h,'<div id="note" role="status"></div>','<div id="note" role="status"></div>\n<dialog id="sure" aria-labelledby="sure-what"><p id="sure-what"></p><p id="sure-more"></p><form method="dialog" class="btns"><button class="btn" value="no" autofocus>취소</button><button class="btn main" id="sure-yes" value="yes"></button></form></dialog>')
open(d+"/index.html","w",encoding="utf8").write(h)
# a question in Triple's own shape: Esc and the focused button are both "no"
j=sub(j,"// Claude's words: a little Markdown","""function sure (what, yes, more = '') {
  const d = $('#sure'); $('#sure-what').textContent = what; $('#sure-more').textContent = more; $('#sure-more').hidden = !more; $('#sure-yes').textContent = yes
  d.returnValue = 'no'; d.showModal()
  return new Promise((done) => d.addEventListener('close', () => done(d.returnValue === 'yes'), { once: true }))
}
// Claude's words: a little Markdown""")
j=sub(j,"!confirm(`\"${c.title}\" 대화를 지울까요?`)","!await sure(`“${c.title}” 대화를 지울까요?`, '지우기', '지운 대화는 되돌릴 수 없어요.')")
j=sub(j,"!confirm('실제로 클릭하고 입력하게 할까요?\\n언제든 Esc를 두 번 누르면 멈춰요.')","!await sure('실제로 클릭하고 입력하게 할까요?', '실제로 하기', '언제든 Esc를 두 번 누르면 멈춰요.')")
j=sub(j,"confirm('보낸 것, 결제, 삭제 기록을 모두 지울까요?')","await sure('보낸 것, 결제, 삭제 기록을 모두 지울까요?', '지우기')")
j=sub(j,"confirm('최근에 한 일을 모두 지울까요?')","await sure('최근에 한 일을 모두 지울까요?', '지우기')")
j=sub(j,"confirm(`\"${r.name}\"을(를) 지울까요?`)","await sure(`“${r.name}” 배운 일을 지울까요?`, '지우기')")
assert "confirm(" not in j
# the step being done has Triple's cursor beside it
j=sub(j,"running ? el('i') : icon('ok'), label","running ? el('i', null, icon('mark')) : icon('ok'), el('span', { textContent: label })")
# pages: what belongs together stands together
j=sub(j,"$('#page').replaceChildren(","sheet(",0)
j=sub(j,"function row (title","""function sheet (...parts) { // a heading and what follows it are one part
  const top = el('header', null), groups = []
  for (const p of parts) {
    if (p.localName === 'h2') groups.push(el('section', null, p, el('div')))
    else if (!groups.length && (p.localName === 'h1' || p.localName === 'p')) top.append(p)
    else { if (!groups.length) groups.push(el('section', { className: 'plain' }, el('div'))); groups[groups.length - 1].lastChild.append(p) }
  }
  $('#page').replaceChildren(top, ...groups)
}
function more (name, ...kids) { // what is rarely wanted, behind one button
  const d = el('details', { className: 'more' }, el('summary', { title: '더 보기' }, icon('dots')), el('div', null, ...kids))
  d.firstChild.setAttribute('aria-label', name + ' 더 보기'); return d
}
function row (title""")
j=sub(j,"""        btn('고치기', () => pages.skill(r.name)),
""","""        more(r.name, btn('고치기', () => pages.skill(r.name)),
""")
j=sub(j,"mine() } })))\n        : [el('p', { textContent: '아직 배운 일이 없어요.' })]))","mine() } }))))\n        : [el('p', { textContent: '아직 배운 일이 없어요.' })]))")
j=sub(j,"`${r.steps}단계`, btn('하기'","`${r.said && r.said !== r.name ? `“${r.said}”라고 하면 시작해요. ` : ''}${r.steps}단계`, btn('하기'")
j=re.sub(r"flip\((.{0,30}?), '↳ ",r"flip.sub(\1, '",j); assert "↳" not in j
j=sub(j,"    const from = el('input', { type: 'time'","    flip.sub = (...a) => { const r = flip(...a); r.classList.add('sub'); return r }\n    const from = el('input', { type: 'time'")
j=sub(j,"      field('name', '이름'","      el('h2', { textContent: '이름과 말투' }), field('name', '이름'")
h1="  text.style.height = 'auto'; text.style.height = Math.min(text.scrollHeight, 200) + 'px'\n"; h2="  text.placeholder = open ? '이어서 할 일 적기' : '컴퓨터로 할 일을 적거나 말해 주세요'\n"
j=sub(j,h1+h2,h2+h1) # the height is measured after the hint is there
open(d+"/app.js","w",encoding="utf8").write(j)
