import { test } from '../fixtures';
import { expect } from '@playwright/test';

test.describe.configure({ mode: 'serial' });

let FORM_TITLE: string;

test.beforeAll(async ({ browserName }) => {
  FORM_TITLE = `NEET Check-in ${browserName} ${Date.now()}`;
});

test('create form with categories', async ({
  formTemplatesPage,
  formTemplateBuilderPage: builder,
  page,
}) => {
  await formTemplatesPage.goto();
  await formTemplatesPage.clickNewFormTemplateButton();
  await expect(page).toHaveURL(/\/admin\/form-templates\/new/);
  await builder.fillFormMetadata(FORM_TITLE, String(Date.now() % 100000));

  //add first category with one field
  await builder.addCategory('Career Path');
  await builder.addTextField('What field are you in?', 'career_field');

  //add second category with two fields
  await builder.addCategory('Current Status');
  const options = [
    'I am in employment.',
    'I am in education.',
    'I am in training',
    'None of the above',
  ];
  await builder.addMultiSelectFieldToCategory(
    'Current Status',
    'Select all that are true:',
    'select_field',
    options
  );
  await builder.addTextFieldToCategory(
    'Current Status',
    'Please provide details to your answer above:',
    'details_field'
  );

  await builder.submitFormAndConfirm();
});

// shared by every test after the first: open the existing template.
test.describe('editing NEET Check-in', () => {
  test.beforeEach(
    async ({ formTemplatesPage, formTemplateBuilderPage: builder, page }) => {
      await formTemplatesPage.goto();
      await formTemplatesPage.editFormTemplateByName(FORM_TITLE);
      await expect(builder.titleInput).toHaveValue(FORM_TITLE);
      await expect(page.getByTestId('EditIcon').first()).toBeVisible();
    }
  );

  test('moves a category down', async ({
    page,
  }) => {
    await page
      .locator('.MuiGrid-root > div:nth-child(3) > .MuiButtonBase-root')
      .first()
      .click();

    // instead of checking by nth-child position, check the order of the rows
    const names = page.getByText(/Career Path|Current Status/);
    await expect(names.first()).toHaveText('Current Status');
    await expect(names.last()).toHaveText('Career Path');
  });

  test('moves a category up', async ({
    page,
  }) => {
    await page
      .locator('div:nth-child(13) > div > .MuiButtonBase-root')
      .first()
      .click();
    const names = page.getByText(/Career Path|Current Status/);
    await expect(names.first()).toHaveText('Career Path');
    await expect(names.last()).toHaveText('Current Status');
  });

  test('deletes a category', async ({
    formTemplateBuilderPage: builder,
    page,
  }) => {
    await builder.versionInput.fill('2');
    await page
      .locator('.MuiGrid-root > div:nth-child(4) > .MuiButtonBase-root')
      .first()
      .click();
    await page.getByRole('button', { name: 'Delete' }).click();

    await expect(page.getByText('Career Path')).toHaveCount(0);
    await expect(page.getByLabel('What field are you in?')).toHaveCount(0);
    await expect(page.getByText('Current Status')).toBeVisible();
    await expect(
      page.getByLabel('Please provide details to your answer above:')
    ).toBeVisible();

    await builder.submitFormAndConfirm();
  });

  test('edits a category without saving', async ({
    formTemplateBuilderPage: builder,
    page,
  }) => {
    await page
      .locator('div:nth-child(3) > div:nth-child(2) > .MuiButtonBase-root')
      .first()
      .click();
    await builder.englishCategoryNameInput.clear();
    await builder.cancelCategoryButton.click();

    await expect(page.getByText('Current Status')).toBeVisible();
  });

  test('edits a category', async ({
    formTemplateBuilderPage: builder,
    page,
  }) => {
    await builder.versionInput.fill('3');
    await page
      .locator('div:nth-child(3) > div:nth-child(2) > .MuiButtonBase-root')
      .first()
      .click();
    await builder.englishCategoryNameInput.fill('NEET Status');
    await builder.saveCategoryButton.click();

    await expect(page.getByText('Current Status')).toHaveCount(0);
    await expect(page.getByText('NEET Status')).toBeVisible();

    await builder.submitFormAndConfirm();
  });

  test('adds a visibility condition to an entire category', async ({
    formTemplateBuilderPage: builder,
    page,
  }) => {
    await builder.versionInput.fill('4');

    await builder.addCategory('Career Path');
    await builder.addTextFieldToCategory(
      'Career Path',
      'Career Goals',
      'career_goals'
    );

    // add the visibility condition to NEET Status category
    await page
      .locator('div:nth-child(3) > div:nth-child(2) > .MuiButtonBase-root')
      .first()
      .click();
    await builder.conditionalSwitch.check();
    //fill in the condition
    await page.getByRole('textbox', { name: 'Career Goals' }).click();
    await page
      .getByRole('textbox', { name: 'Career Goals' })
      .fill('software engineer');
    await builder.saveCategoryButton.click();

    //adding a field under the NEET Status category shows the saved condition
    await page.getByRole('button', { name: 'Add Field' }).first().click();
    await expect(
      page.getByRole('textbox', { name: 'Career Goals' })
    ).toContainText('software engineer');
    await builder.cancelFieldDetailsButton.click();

    //click the edit icon for the NEET Status category shows the saved condition
    await page
      .locator(
        '#form-container > div:nth-child(2) > div:nth-child(2) > .MuiButtonBase-root'
      )
      .click();
    await expect(
      page.getByLabel('Edit Category').locator('form')
    ).toContainText('software engineer');
    await builder.cancelFieldDetailsButton.click();
    await builder.submitFormAndConfirm();
  });

  test('deletes all questions in a category then deletes the category', async ({
    formTemplatesPage,
    formTemplateBuilderPage: builder,
    page,
  }) => {
    await builder.versionInput.fill('5');
    
    //turn conditional switch off for NEET Status before deleting Career Path, 
    //otherwise the conditional switch for NEET Status is inaccessible
    await page
      .locator(
        '#form-container > div:nth-child(2) > div:nth-child(2) > .MuiButtonBase-root'
      )
      .click();
    await builder.conditionalSwitch.uncheck();
    await builder.saveCategoryButton.click();

    // delete the question first, then its category
    await page
      .locator('div:nth-child(16) > div:nth-child(4) > .MuiButtonBase-root')
      .click();
    await page
      .locator('div:nth-child(13) > div:nth-child(4) > .MuiButtonBase-root')
      .click();
    await page.getByRole('button', { name: 'Delete' }).click();

    await expect(page.getByText('Career Path')).toHaveCount(0);
    await expect(page.getByText('NEET Status')).toBeVisible();

    await builder.submitFormAndConfirm();

    //archive the form template to clean up after the test
    await formTemplatesPage.archiveFormTemplateByName(FORM_TITLE);
  });
});
