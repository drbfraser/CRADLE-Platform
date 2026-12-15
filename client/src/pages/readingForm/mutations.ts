import { ReadingField, ReadingState } from './state';
import {
  saveDrugHistoryAsync,
  saveReadingAsync,
  updateReadingAsync,
} from 'src/shared/api';

import { getSymptomsFromFormState } from './symptoms/symptoms';
import { useMutation } from '@tanstack/react-query';

const getSubmitObject = (patientId: string, values: ReadingState) => {
  const currentTimestamp = Math.floor(Date.now() / 1000);

  // user ID and healthcare worker ID should be moved to the backend
  return {
    patientId: patientId,
    dateTaken: currentTimestamp,
    ...getReadingFields(values),
  };
};

const getReadingFields = (values: ReadingState) => {
  const submitValues = {
    diastolicBloodPressure: values[ReadingField.bpDiastolic],
    systolicBloodPressure: values[ReadingField.bpSystolic],
    heartRate: values[ReadingField.heartRate],
    symptoms: getSymptomsFromFormState(values, true),
  } as any;

  if (values[ReadingField.urineTest]) {
    submitValues['urineTests'] = {
      leukocytes: values[ReadingField.leukocytes],
      nitrites: values[ReadingField.nitrites],
      glucose: values[ReadingField.glucose],
      protein: values[ReadingField.protein],
      blood: values[ReadingField.blood],
    };
  }

  return submitValues;
};

export const useAddReadingMutation = (
  patientId: string,
  oldDrugHistory: string | undefined
) =>
  useMutation({
    mutationFn: async (values: ReadingState) => {
      const submitValues = getSubmitObject(patientId, values);

      try {
        await saveReadingAsync(submitValues);

        const newDrugHistory = values[ReadingField.drugHistory];
        if (oldDrugHistory !== newDrugHistory) {
          await saveDrugHistoryAsync(newDrugHistory, patientId);
        }
      } catch (e) {
        console.error(e);
        throw e;
      }
    },
  });

export const useUpdateReadingMutation = (
  readingId: string,
  isFlaggedForFollowUp: boolean
) =>
  useMutation({
    // The form has no follow-up field, so the saved value is sent back unchanged.
    mutationFn: (values: ReadingState) =>
      updateReadingAsync(readingId, {
        ...getReadingFields(values),
        isFlaggedForFollowUp,
      }),
  });
