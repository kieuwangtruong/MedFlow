/**
 * Explicit danger phrases in what a patient wrote.
 *
 * This is the safety net around the AI model, not a replacement for it: it can raise an
 * alarm when the model is asleep or unsure, and it can never lower one.
 */

const TONE_MARKS = /[\u0300\u0301\u0303\u0309\u0323]/g;
const CLAUSE_BREAKS = /[.,;:!?()\n\r]+|\s(?:nhưng|nhung|tuy nhiên|tuy nhien)\s/g;

// level 1: life threat now; level 2: must be seen within minutes.
// `notAfter` / `notBefore` settle words that look the same once accents are missing.
const RULES = [
  { code: 'CARDIAC_OR_RESPIRATORY_ARREST', label: 'Ngừng tim hoặc ngừng thở', level: 1, phrases: ['ngừng tim', 'ngưng tim', 'ngừng thở', 'ngưng thở', 'không thở được', 'cardiac arrest', 'respiratory arrest'] },
  { code: 'LOSS_OF_CONSCIOUSNESS', label: 'Mất ý thức hoặc bất tỉnh', level: 1, phrases: ['hôn mê', 'bất tỉnh', 'mất ý thức', 'mất tri giác', 'gọi không tỉnh', 'gọi không dậy', 'lay không dậy', 'ngất', 'unresponsive'], notBefore: { ngất: ['mui'] } },
  { code: 'SEIZURE_ACTIVE', label: 'Co giật', level: 1, phrases: ['co giật', 'giật toàn thân', 'sùi bọt mép', 'lên cơn động kinh'] },
  { code: 'SHOCK_OR_ANAPHYLAXIS', label: 'Sốc hoặc nghi phản vệ', level: 1, phrases: ['sốc phản vệ', 'phản vệ', 'sốc', 'anaphylaxis'], notAfter: { sốc: ['cham', 'san', 'con'] } },
  { code: 'SUDDEN_NEURO_DEFICIT', label: 'Dấu hiệu thần kinh cần đánh giá khẩn cấp', level: 2, phrases: ['yếu nửa người', 'liệt nửa người', 'tê nửa người', 'yếu một bên', 'liệt một bên', 'tê một bên', 'méo miệng', 'méo mồm', 'nói ngọng', 'nói khó', 'nói đớ', 'tai biến', 'đột quỵ', 'đột quị', 'acute stroke'] },
  { code: 'SEVERE_BREATHING_DIFFICULTY', label: 'Khó thở nghiêm trọng', level: 2, phrases: ['khó thở nặng', 'khó thở dữ dội', 'khó thở nghiêm trọng', 'khó thở thanh quản', 'thở không nổi', 'thở hổng nổi', 'không nói được câu dài', 'tím tái', 'tím môi', 'môi tím'] },
  { code: 'ACUTE_CHEST_PAIN', label: 'Đau ngực cấp', level: 2, phrases: ['đau thắt ngực', 'đau ngực dữ dội', 'đau nhói ngực dữ dội', 'bóp nghẹt ngực', 'chest pain'] },
  { code: 'SEVERE_BLEEDING', label: 'Chảy máu nghiêm trọng', level: 2, phrases: ['chảy máu nhiều', 'ra máu nhiều', 'máu chảy liên tục', 'chảy máu không cầm', 'máu không cầm', 'chảy máu ồ ạt'] },
  { code: 'GI_BLEEDING', label: 'Nôn hoặc ho ra máu', level: 2, phrases: ['nôn ra máu', 'ói ra máu', 'ho ra máu', 'hemoptysis', 'hematemesis'] },
  { code: 'SEVERE_TRAUMA', label: 'Chấn thương nghiêm trọng', level: 2, phrases: ['chấn thương đầu nặng', 'chấn thương nặng', 'vết thương thấu bụng', 'gãy xương hở'] },
];

const NEGATIONS = new Set(['khong', 'ko', 'k', 'kh', 'khg', 'hok', 'chua', 'chang', 'cha']);
const NEGATIONS_WITH_ACCENT = new Set(['hổng', 'hông']);
// Words that may stand between a negation and the thing it denies.
const BRIDGES = new Set(['bi', 'co', 'thay', 'he', 'con', 'cam', 'giac', 'dau', 'hieu', 'trieu', 'chung', 'them', 'cung', 'gi', 'phai', 'la', 'tung', 'bao', 'gio']);
const LIST_WORDS = new Set(['hay', 'hoac', 'lan']);

/** "hoà" and "hòa" are the same word: keep the letters, move the tone to the end. */
function canonical(word) {
  const decomposed = word.normalize('NFD');
  const tone = decomposed.match(TONE_MARKS)?.[0] || '';
  return decomposed.replace(TONE_MARKS, '').normalize('NFC') + tone;
}

function fold(word) {
  return word.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/đ/g, 'd');
}

function toWords(text) {
  return (String(text).toLowerCase().normalize('NFC').match(/[\p{L}\p{N}]+/gu) || []).map((raw) => ({
    raw,
    folded: fold(raw),
    canonical: canonical(raw),
    plain: /^[a-z0-9]+$/.test(raw),
  }));
}

/** A word typed without accents may stand for any accented form; "ngạt" never stands for "ngất". */
function sameWord(typed, wanted) {
  return typed.canonical === wanted.canonical || (typed.plain && typed.folded === wanted.folded);
}

function isNegation(word, previous) {
  if (NEGATIONS_WITH_ACCENT.has(word.raw)) return true;
  if (!NEGATIONS.has(word.folded)) return false;
  if (word.plain) return !(word.folded === 'chua' && previous?.folded === 'o'); // "ợ chua" is heartburn
  return ['không', 'chưa', 'chẳng', 'chả'].includes(word.raw);
}

function isNegated(words, start) {
  let index = start - 1;
  while (index >= 0) {
    if (isNegation(words[index], words[index - 1])) return true;
    if (LIST_WORDS.has(words[index].folded)) {
      // "không sốt hay co giật": the negation covers the whole list.
      return words.slice(0, index).some((word, i) => isNegation(word, words[i - 1]));
    }
    if (!BRIDGES.has(words[index].folded)) return false;
    index -= 1;
  }
  return false;
}

function phraseStartsAt(words, wanted, start) {
  return start + wanted.length <= words.length
    && wanted.every((word, offset) => sameWord(words[start + offset], word));
}

const COMPILED = RULES.map((rule) => ({
  ...rule,
  phrases: rule.phrases.map((text) => ({
    text,
    words: toWords(text),
    notBefore: rule.notBefore?.[text] || [],
    notAfter: rule.notAfter?.[text] || [],
  })),
}));

/**
 * @param {string} text
 * @returns {{code: string, label: string, level: 1|2, phrase: string}[]} most serious first
 */
function findRedFlags(text) {
  const clauses = String(text || '').split(CLAUSE_BREAKS).map(toWords);
  const found = [];
  for (const rule of COMPILED) {
    const match = rule.phrases.find((phrase) => clauses.some((words) => words.some((_, start) => {
      if (!phraseStartsAt(words, phrase.words, start)) return false;
      const before = words[start - 1];
      const after = words[start + phrase.words.length];
      const typedPlain = words.slice(start, start + phrase.words.length).every((word) => word.plain);
      if (typedPlain && before && phrase.notAfter.includes(before.folded)) return false;
      if (typedPlain && after && phrase.notBefore.includes(after.folded)) return false;
      return !isNegated(words, start);
    })));
    if (match) found.push({ code: rule.code, label: rule.label, level: rule.level, phrase: match.text });
  }
  return found.sort((left, right) => left.level - right.level);
}

/** Lower-case, accent-free text with single spaces. */
function normalizeVietnamese(value) {
  return toWords(value || '').map((word) => word.folded).join(' ');
}

module.exports = { findRedFlags, normalizeVietnamese };
