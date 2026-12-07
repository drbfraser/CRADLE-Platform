import { expect } from '@playwright/test';
import { test } from '../fixtures';

test.describe('Form template builder', () => {
  test.use({ locale: 'pl-PL' });

  test('defaults the form language to the browser language', async ({
    formTemplatesPage,
    formTemplateBuilderPage,
    browserName,
  }) => {
    const formTemplateTitle = `Multi Language Medical Form ${browserName} ${Date.now()}`;

    //Check language contains browser language 'Polish'
    await formTemplateBuilderPage.goto();
    await expect(formTemplateBuilderPage.languageInput).toHaveValue('Polish');

    //Create form with default version
    await formTemplateBuilderPage.titleInput.fill(formTemplateTitle);
    await formTemplateBuilderPage.versionInput.fill(
      String(Date.now() % 100000)
    );

    //Add second language 'English', fill in title for second language
    await formTemplateBuilderPage.addLanguage('English');
    await formTemplateBuilderPage.closeLanguageDialogButton.click();
    await formTemplateBuilderPage.selectViewLanguageOption('English');
    await formTemplateBuilderPage.titleInput.fill(
      formTemplateTitle + ' (English)'
    );
    await expect(formTemplateBuilderPage.languageInput).toHaveValue(
      /Polish.*English|English.*Polish/
    );

    //Add category, text field for both languages
    await formTemplateBuilderPage.addCategoryWithTranslations({
      Polish: 'Informacje Osobiste',
      English: 'Personal Information',
    });
    await formTemplateBuilderPage.addTextFieldWithTranslations(
      { Polish: 'Pełne Imię I Nazwisko', English: 'Full Name' },
      'full_name'
    );

    //Submit template
    await formTemplateBuilderPage.submitButton.click();
    await formTemplateBuilderPage.confirmSubmitButton.click();

    //Check template exists and archive template
    await formTemplatesPage.expectFormTemplateToBeListed(formTemplateTitle);
    await formTemplatesPage.archiveFormTemplateByName(formTemplateTitle);
    await expect(
      formTemplatesPage.getFormTemplateRowByName(formTemplateTitle)
    ).not.toBeVisible();
  });
});

for (const { locale, expectedLanguage } of [
  { locale: 'pl-PL', expectedLanguage: 'Polish' },
  { locale: 'en-US', expectedLanguage: 'English' },
]) {
  test.describe(`Verify form browser language with browser locale ${locale}`, () => {
    test.use({ locale });

    // Create a template through the API to keep this test independent of the first test
    test(`selects ${expectedLanguage} as the default form language`, async ({
      api,
      customFormPage,
      browserName,
    }) => {
      const templateName = `E2E Multi Language ${browserName} ${test.info().workerIndex}-${Date.now()}`;
      const createResponse = await api.post('/api/forms/v2/templates/body', {
        data: {
          classification: {
            name: { english: templateName, polish: `${templateName} Polish` },
          },
          version: Date.now() % 100000,
          questions: [
            {
              questionType: 'STRING',
              required: false,
              order: 0,
              questionText: { english: 'Full Name', polish: 'Pełne Imię' },
              mcOptions: [],
              visibleCondition: [],
              isBlank: true,
            },
          ],
        },
      });
      expect(createResponse.ok()).toBeTruthy();
        const templateId = (await createResponse.json()).id as string;

        try {
      await customFormPage.goto();
      // Set default language from the browser locale
      await customFormPage.selectTemplate(templateName);
      // Check set default to both languages
      await expect(customFormPage.languageCombobox).toHaveValue(
        expectedLanguage
      );
      await customFormPage.fetchForm();
        } finally {
          await api.put(`/api/forms/v2/templates/${templateId}`, {
            params: { archived: true },
          });
        }
    });
  });
}
