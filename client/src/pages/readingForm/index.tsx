import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { Form, Formik, FormikHelpers, FormikProps } from 'formik';
import {
  Box,
  LinearProgress,
  Step,
  Stepper,
  StepLabel,
  useMediaQuery,
  useTheme,
} from '@mui/material';

import { PrimaryButton, SecondaryButton } from 'src/shared/components/Button';
import APIErrorToast from 'src/shared/components/apiErrorToast/APIErrorToast';
import PatientHeader from 'src/shared/components/patientHeader/PatientHeader';
import usePatient from 'src/shared/hooks/patient';
import { VitalSigns } from './vitalSigns';
import { vitalSignsValidationSchema } from './vitalSigns/validation';
import { Symptoms } from './symptoms';
import { getReadingAsync } from 'src/shared/api';
import { ReadingState, getReadingState } from './state';
import { getReadingStateFromReading } from './editState';
import { Confirmation } from './confirmation';
import { useAddReadingMutation, useUpdateReadingMutation } from './mutations';

type RouteParams = {
  patientId: string;
  readingId?: string;
};

const pages = [
  {
    name: 'Symptoms',
    component: Symptoms,
    validationSchema: undefined,
  },
  {
    name: 'Vital Signs',
    component: VitalSigns,
    validationSchema: vitalSignsValidationSchema,
  },
  {
    name: 'Confirmation',
    component: Confirmation,
    validationSchema: undefined,
  },
];

export const ReadingFormPage = () => {
  const theme = useTheme();
  const isBigScreen = useMediaQuery(theme.breakpoints.up('lg'));

  const navigate = useNavigate();
  const { patientId, readingId } = useParams() as RouteParams;
  const isEditing = readingId !== undefined;
  const { patient } = usePatient(patientId);

  const newReadingQuery = useQuery({
    queryKey: ['patientReading', patientId],
    queryFn: () => getReadingState(patientId),
    enabled: !isEditing,
  });
  const savedReadingQuery = useQuery({
    queryKey: ['reading', readingId],
    queryFn: () => getReadingAsync(readingId!),
    enabled: isEditing,
    gcTime: 0,
  });
  const readingQuery = isEditing ? savedReadingQuery : newReadingQuery;
  const initialValues = isEditing
    ? savedReadingQuery.data &&
      getReadingStateFromReading(savedReadingQuery.data)
    : newReadingQuery.data;

  const addReading = useAddReadingMutation(
    patientId,
    newReadingQuery.data?.drugHistory
  );
  const updateReading = useUpdateReadingMutation(
    readingId ?? '',
    Boolean(savedReadingQuery.data?.isFlaggedForFollowUp)
  );
  const saveReading = isEditing ? updateReading : addReading;

  const [pageNum, setPageNum] = useState(0);
  const PageComponent = pages[pageNum].component;
  const isFinalPage = pageNum === pages.length - 1;

  const handleNextStep = (
    values: ReadingState,
    helpers: FormikHelpers<ReadingState>
  ) => {
    if (isFinalPage) {
      saveReading.mutate(values, {
        onSuccess: () => {
          helpers.setSubmitting(false);
          navigate(`/patients/${patientId}`);
        },
        onError: () => {
          helpers.setSubmitting(false);
        },
      });
    } else {
      helpers.setTouched({});
      helpers.setSubmitting(false);
      setPageNum(pageNum + 1);
    }
  };

  return (
    <Box
      sx={{
        display: 'flex',
        flexDirection: 'column',
        gap: '2rem',
        margin: '0 auto',
        maxWidth: '1250px',
      }}>
      {readingQuery.isError && <APIErrorToast />}
      {saveReading.isError && (
        <APIErrorToast onClose={() => saveReading.reset()} />
      )}

      <PatientHeader
        title={isEditing ? 'Edit Reading' : 'New Reading'}
        patient={patient}
      />

      <Stepper
        activeStep={pageNum}
        orientation={isBigScreen ? 'horizontal' : 'vertical'}>
        {pages.map((page, index) => (
          <Step key={index}>
            <StepLabel>{page.name}</StepLabel>
          </Step>
        ))}
      </Stepper>

      {!initialValues ? (
        <LinearProgress />
      ) : (
        <Formik
          initialValues={initialValues}
          onSubmit={handleNextStep}
          validationSchema={pages[pageNum].validationSchema}>
          {(formikProps: FormikProps<ReadingState>) => (
            <Form>
              <PageComponent formikProps={formikProps} />

              <Box sx={{ marginTop: '2rem' }}>
                <SecondaryButton
                  onClick={() => setPageNum(pageNum - 1)}
                  disabled={pageNum === 0 || saveReading.isPending}>
                  Back
                </SecondaryButton>
                <PrimaryButton
                  sx={{ float: 'right' }}
                  type="submit"
                  disabled={saveReading.isPending}>
                  {isFinalPage ? (isEditing ? 'Save' : 'Create') : 'Next'}
                </PrimaryButton>
              </Box>
            </Form>
          )}
        </Formik>
      )}
    </Box>
  );
};
