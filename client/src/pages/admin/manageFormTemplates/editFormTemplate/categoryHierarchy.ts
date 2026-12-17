import { TQuestion } from 'src/shared/types/form/formTemplateTypes';

// True if the question sits anywhere inside the given category.
// Stops if parent categories loop, so bad data can't freeze the page.
export const isInsideCategory = (
  questions: TQuestion[],
  question: TQuestion,
  categoryOrder: number
): boolean => {
  const visited = new Set<number>();
  let current = question.categoryIndex;
  while (current !== null && questions[current] && !visited.has(current)) {
    if (current === categoryOrder) return true;
    visited.add(current);
    current = questions[current].categoryIndex;
  }
  return false;
};
