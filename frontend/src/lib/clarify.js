const escapeRegExp = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

// Re-asks a question after the user picked a clarification option:
// "revenue by date" + term "date" + option "order_date" -> "revenue by order_date".
export function applyClarification(question, term, option) {
  if (!term) return `${question} (${option})`;
  const pattern = new RegExp(`\\b${escapeRegExp(term)}\\b`, "i");
  if (!pattern.test(question)) return `${question} (${option})`;
  return question.replace(pattern, () => option); // a function avoids "$&"-style replacement tokens
}