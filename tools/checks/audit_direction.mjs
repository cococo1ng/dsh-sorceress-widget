// 方向体检：direction 是否真的参与解读（0.60.4 建立）
//
// 背景：direction 原来只改开场那一句，正文全是塔罗本位语汇（「水＝情感与关系」），
// 于是问财运、问事业都被读成感情问题。这个闸门用词频把「方向形同虚设」判红。
//
//     node tools/checks/audit_direction.mjs
//
import { createEngine, renderReadingText, DIRECTIONS } from '../../plugin/srs-engine.mjs'

const ROOT = new URL('../../', import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')
const eng = createEngine(ROOT)

const WORDS = {
  love: ['感情', '关系', '两个人', '对方', '爱', '亲密', '伴侣', '分手', '复合', '喜欢', '心动', '期待', '情绪', '情感'],
  money: ['钱', '收入', '支出', '预算', '成本', '财务', '现金流', '投资', '回报', '账', '价格', '花销', '存款', '资产'],
  work: ['工作', '事业', '职位', '项目', '团队', '老板', '同事', '升职', '跳槽', '业务', '客户', '汇报', '岗位', '面试'],
}
const N = 40
let fails = 0
function ok(name, cond, extra = '') {
  if (cond) console.log('✓ ' + name)
  else { fails += 1; console.log('✗ ' + name + (extra ? '  ' + JSON.stringify(extra) : '')) }
}

function countWords(text) {
  const out = { love: 0, money: 0, work: 0 }
  for (const [k, list] of Object.entries(WORDS)) {
    for (const w of list) {
      if (w === '他' || w === '她') continue
      let i = 0
      while ((i = text.indexOf(w, i)) >= 0) { out[k] += 1; i += w.length }
    }
  }
  return out
}

const stat = {}
for (const dir of DIRECTIONS) {
  const acc = { love: 0, money: 0, work: 0 }
  let chars = 0
  for (let seed = 1; seed <= N; seed += 1) {
    const r = eng.drawSpread('three', { seed: seed * 7919, direction: dir })
    const text = renderReadingText({ ...r, direction: dir, spread: 'three', question: '测试' })
    chars += text.length
    const c = countWords(text)
    acc.love += c.love; acc.money += c.money; acc.work += c.work
  }
  stat[dir] = { ...acc, avgChars: Math.round(chars / N) }
}

console.log('方向     感情类  财务类  事业类  平均字数')
for (const dir of DIRECTIONS) {
  const s = stat[dir]
  console.log(dir.padEnd(8), String(s.love).padStart(5), String(s.money).padStart(6),
    String(s.work).padStart(6), String(s.avgChars).padStart(8))
}

const g = stat.general
ok('财运方向：感情类词显著少于综合（< 60%）', stat.wealth.love < g.love * 0.6, [stat.wealth.love, g.love])
ok('财运方向：财务类词是综合的 3 倍以上', stat.wealth.money > g.money * 3, [stat.wealth.money, g.money])
ok('事业方向：感情类词不超过综合', stat.career.love <= g.love, [stat.career.love, g.love])
ok('感情方向：感情类词最多（爱与关系本来就该多）',
  stat.love.love > stat.wealth.love && stat.love.love > stat.career.love, [stat.love.love, stat.wealth.love])
ok('学业方向：感情类词显著少于综合（< 60%）', stat.study.love < g.love * 0.6, [stat.study.love, g.love])

// 专有语汇必须落到文本里（防止只改词表、没接进 richReading）
for (const [dir, w] of [['wealth', '现金流与预算'], ['career', '执行与交付'], ['love', '情感与关系']]) {
  let hit = false
  for (let seed = 1; seed <= N && !hit; seed += 1) {
    const r = eng.drawSpread('three', { seed: seed * 7919, direction: dir })
    const text = renderReadingText({ ...r, direction: dir, spread: 'three', question: '测试' })
    if (text.includes(w)) hit = true
  }
  ok(dir + ' 的解读里出现「' + w + '」', hit)
}

// 方向标记：wealth 的文本里不该再出现「水（情感与关系）」
let leak = 0
for (let seed = 1; seed <= N; seed += 1) {
  const r = eng.drawSpread('three', { seed: seed * 7919, direction: 'wealth' })
  const text = renderReadingText({ ...r, direction: 'wealth', spread: 'three', question: '测试' })
  if (text.includes('水（情感与关系）')) leak += 1
}
ok('财运方向不再出现「水（情感与关系）」', leak === 0, leak)

// ── 方向要点与倾向段（0.61.0，数据来自 Deckaura，MIT）──────────────
const sample = eng.drawSpread('three', { seed: 2026, direction: 'wealth' })
const wealthTxt = renderReadingText({ ...sample, direction: 'wealth', spread: 'three', question: '测试' })
const careerTxt = renderReadingText({ ...sample, direction: 'career', spread: 'three', question: '测试' })
const loveTxt = renderReadingText({ ...sample, direction: 'love', spread: 'three', question: '测试' })
const generalTxt = renderReadingText({ ...sample, direction: 'general', spread: 'three', question: '测试' })
ok('财运解读带逐牌方向要点', wealthTxt.includes('在财运上，它说的是'))
ok('事业解读带逐牌方向要点', careerTxt.includes('在事业上，它说的是'))
ok('感情解读带逐牌方向要点', loveTxt.includes('在感情上，它说的是'))
ok('综合方向不硬凑方向要点', !generalTxt.includes('在综合上，它说的是'))
ok('三个方向的要点不完全相同（不是同一句套娃）',
  new Set([wealthTxt, careerTxt, loveTxt]).size === 3)
ok('解读里有 Yes / Maybe / No 倾向段',
  wealthTxt.includes('倾向：按这') && wealthTxt.includes('张支持') && wealthTxt.includes('张反对'))
ok('倾向段写明「只回答大概顺不顺」', wealthTxt.includes('只回答「大概顺不顺」'))

console.log('')
if (fails) {
  console.log('❌ 方向体检 ' + fails + ' 项未过')
  process.exit(1)
}
console.log('✅ 方向体检全绿')
