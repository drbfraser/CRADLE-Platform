import { describe, expect, it } from 'vitest';
import { Reading } from 'src/shared/types/readingTypes';
import { getReadingStateFromReading } from './editState';
import { ReadingField } from './state';
import { getSymptomsFromFormState } from './symptoms/symptoms';

const makeReading = (overrides: Partial<Reading> = {}) =>
  ({
    id: 'reading-1',
    patientId: 'patient-1',
    systolicBloodPressure: 150,
    diastolicBloodPressure: 95,
    heartRate: 80,
    symptoms: [],
    ...overrides,
  }) as Reading;

describe('getReadingStateFromReading', () => {
  it('fills the vital signs', () => {
    const state = getReadingStateFromReading(makeReading());

    expect(state[ReadingField.bpSystolic]).toBe('150');
    expect(state[ReadingField.bpDiastolic]).toBe('95');
    expect(state[ReadingField.heartRate]).toBe('80');
    expect(state[ReadingField.urineTest]).toBe(false);
  });

  it('ticks known symptoms and keeps the rest as other symptoms', () => {
    const state = getReadingStateFromReading(
      makeReading({
        symptoms: ['Headache', 'blurred vision', ' Dizzy ', 'Swollen feet', ''],
      })
    );

    expect(state[ReadingField.headache]).toBe(true);
    expect(state[ReadingField.blurredVision]).toBe(true);
    expect(state[ReadingField.bleeding]).toBe(false);
    expect(state[ReadingField.otherSymptoms]).toBe('Dizzy, Swollen feet');
    expect(getSymptomsFromFormState(state, true)).toEqual([
      'Headache',
      'Blurred vision',
      'Dizzy, Swollen feet',
    ]);
  });

  it('fills the urine test', () => {
    const state = getReadingStateFromReading(
      makeReading({
        urineTests: {
          leukocytes: '+',
          nitrites: '++',
          glucose: 'NAD',
          protein: '+++',
          blood: 'NAD',
        },
      })
    );

    expect(state[ReadingField.urineTest]).toBe(true);
    expect(state[ReadingField.leukocytes]).toBe('+');
    expect(state[ReadingField.nitrites]).toBe('++');
    expect(state[ReadingField.protein]).toBe('+++');
  });
});
