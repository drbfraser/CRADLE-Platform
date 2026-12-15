import { axiosFetch } from '../core/http';
import { EndpointEnum } from 'src/shared/enums';
import { Reading } from 'src/shared/types/readingTypes';

export const saveReadingAsync = async (reading: any) => {
  const response = await axiosFetch({
    url: EndpointEnum.READINGS,
    method: 'POST',
    data: reading,
  });
  return response.data;
};

export const getReadingAsync = async (readingId: string): Promise<Reading> => {
  const response = await axiosFetch.get(
    `${EndpointEnum.READINGS}/${readingId}`
  );
  return response.data;
};

export const updateReadingAsync = async (readingId: string, reading: any) => {
  const response = await axiosFetch({
    url: `${EndpointEnum.READINGS}/${readingId}`,
    method: 'PUT',
    data: reading,
  });
  return response.data;
};
