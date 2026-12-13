import { Reading } from 'src/shared/types/readingTypes';
import { ReadingField, ReadingState, initialState } from './state';
import { symptomNames } from './symptoms/symptoms';

const fieldsBySymptom = new Map(
  Object.entries(symptomNames).map(([field, name]) => [
    name.toLowerCase(),
    field as ReadingField,
  ])
);

export const getReadingStateFromReading = (reading: Reading): ReadingState => {
  const state: Record<string, string | boolean> = { ...initialState };
  const otherSymptoms: string[] = [];
  for (const symptom of reading.symptoms ?? []) {
    const trimmed = symptom.trim();
    const field = fieldsBySymptom.get(trimmed.toLowerCase());
    if (field) {
      state[field] = true;
    } else if (trimmed) {
      // Symptoms without a checkbox (e.g. typed in or from the phone) are kept here.
      otherSymptoms.push(trimmed);
    }
  }

  return {
    ...state,
    [ReadingField.otherSymptoms]: otherSymptoms.join(', '),
    [ReadingField.bpSystolic]: String(reading.systolicBloodPressure),
    [ReadingField.bpDiastolic]: String(reading.diastolicBloodPressure),
    [ReadingField.heartRate]: String(reading.heartRate),
    [ReadingField.urineTest]: Boolean(reading.urineTests),
    [ReadingField.leukocytes]: reading.urineTests?.leukocytes ?? '',
    [ReadingField.nitrites]: reading.urineTests?.nitrites ?? '',
    [ReadingField.glucose]: reading.urineTests?.glucose ?? '',
    [ReadingField.protein]: reading.urineTests?.protein ?? '',
    [ReadingField.blood]: reading.urineTests?.blood ?? '',
  } as ReadingState;
};
