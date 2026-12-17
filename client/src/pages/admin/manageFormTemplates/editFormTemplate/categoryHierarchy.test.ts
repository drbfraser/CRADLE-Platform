import { describe, expect, test } from 'vitest';
import { QuestionTypeEnum } from 'src/shared/enums';
import { TQuestion } from 'src/shared/types/form/formTemplateTypes';
import { isInsideCategory } from './categoryHierarchy';

const makeQuestion = (
  order: number,
  categoryIndex: number | null,
  questionType = QuestionTypeEnum.CATEGORY
) => ({ order, categoryIndex, questionType }) as unknown as TQuestion;

describe('isInsideCategory', () => {
  const questions = [
    makeQuestion(0, null),
    makeQuestion(1, 0),
    makeQuestion(2, 1, QuestionTypeEnum.STRING),
    makeQuestion(3, null),
  ];

  test('finds direct and nested children', () => {
    expect(isInsideCategory(questions, questions[1], 0)).toBe(true);
    expect(isInsideCategory(questions, questions[2], 1)).toBe(true);
    expect(isInsideCategory(questions, questions[2], 0)).toBe(true);
  });

  test('is false for top-level questions and other categories', () => {
    expect(isInsideCategory(questions, questions[0], 0)).toBe(false);
    expect(isInsideCategory(questions, questions[2], 3)).toBe(false);
  });

  test('does not loop when a category is its own parent', () => {
    const selfParent = [
      makeQuestion(0, 0),
      makeQuestion(1, 0, QuestionTypeEnum.STRING),
    ];
    expect(isInsideCategory(selfParent, selfParent[1], 5)).toBe(false);
  });

  test('does not loop when two categories point at each other', () => {
    const cycle = [
      makeQuestion(0, 1),
      makeQuestion(1, 0),
      makeQuestion(2, 0, QuestionTypeEnum.STRING),
    ];
    expect(isInsideCategory(cycle, cycle[2], 1)).toBe(true);
    expect(isInsideCategory(cycle, cycle[2], 5)).toBe(false);
  });
});
