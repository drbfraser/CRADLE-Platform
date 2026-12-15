import { type Locator, type Page } from '@playwright/test';
import { PageObjectModel } from './page-object-model';

export class FormTemplateBuilderPageModel extends PageObjectModel {
  constructor(page: Page) {
    super(page, '/admin/form-templates/new');
  }

  get titleInput(): Locator {
    return this.page.getByRole('textbox', { name: 'Title' });
  }

  get versionInput(): Locator {
    return this.page.getByRole('textbox', { name: 'Version' });
  }

  get addCategoryButton(): Locator {
    return this.page.getByRole('button', { name: 'Add Category' });
  }

  get languageInput(): Locator {
    return this.page.getByRole('textbox', { name: 'Language' });
  }

  get closeLanguageDialogButton(): Locator {
    return this.page.getByRole('button', { name: 'Close' });
  }

  get englishCategoryNameInput(): Locator {
    return this.page.getByRole('textbox', { name: 'English Category Name' });
  }

  get cancelCategoryButton(): Locator {
    return this.page.getByRole('button', { name: 'Cancel' });
  }

  get saveCategoryButton(): Locator {
    return this.page.getByRole('button', { name: 'Save' });
  }

  get addFieldButton(): Locator {
    return this.page.getByRole('button', { name: 'Add Field' });
  }

  get submitButton(): Locator {
    return this.page.getByRole('button', { name: 'Submit Template' });
  }

  get confirmSubmitButton(): Locator {
    return this.page.getByRole('button', { name: 'Submit' });
  }

  get englishFieldTextInput(): Locator {
    return this.page.getByRole('textbox', { name: 'English Field Text' });
  }

  get questionIdInput(): Locator {
    return this.page.getByRole('textbox', { name: 'Question ID' });
  }

  get numberFieldTypeButton(): Locator {
    return this.page.getByRole('radio', { name: 'Number' });
  }

  get textFieldTypeButton(): Locator {
    return this.page.getByRole('radio', { name: 'Text' });
  }

  get multipleChoiceFieldTypeButton(): Locator {
    return this.page.getByRole('radio', { name: 'Multiple Choice' });
  }

  get multiSelectFieldTypeButton(): Locator {
    return this.page.getByRole('radio', { name: 'Multi Select' });
  }

  get dateFieldTypeButton(): Locator {
    return this.page.getByRole('radio', { name: 'Date' });
  }

  get cancelFieldDetailsButton(): Locator {
    return this.page.getByRole('button', { name: 'Cancel' });
  }

  get saveFieldDetailsButton(): Locator {
    return this.page.getByRole('button', { name: 'Save' });
  }

  get newFormTemplateButton(): Locator {
    return this.page.getByRole('button', { name: 'New Form' });
  }

  get editFieldIcon(): Locator {
    return this.page.locator(
      'div:nth-child(6) > div:nth-child(2) > .MuiButtonBase-root'
    );
  }

  get requiredSwitch(): Locator {
    return this.page.getByRole('checkbox', {
      name: 'Required Make this field',
    });
  }

  get conditionalSwitch(): Locator {
    return this.page.getByRole('checkbox', {
      name: 'Conditional Visibility Set',
    });
  }

  async fillFormMetadata(title: string, version: string) {
    await this.titleInput.fill(title);
    await this.versionInput.fill(version);
  }

  async submitFormAndConfirm() {
    await this.submitButton.click();
    await this.confirmSubmitButton.click();
    await this.page.waitForURL('**/admin/form-templates');
  }

  async fillFieldDetails(fieldText: string, questionId: string) {
    await this.englishFieldTextInput.fill(fieldText);
    await this.questionIdInput.fill(questionId);
    await this.saveFieldDetailsButton.click();
  }

  private async fillOptions(options: string[]) {
    for (const [index, option] of options.entries()) {
      await this.page
        .getByRole('button', { name: 'Add Option', exact: true })
        .click();
      await this.page
        .getByRole('textbox', { name: `English Option ${index + 1}` })
        .fill(option);
    }
  }

  //multiple languages supported
  async addCategory(names: string | Record<string, string>) {
    await this.addCategoryButton.click();

    const categoryNames =
      typeof names === 'string' ? { English: names } : names;

    for (const [language, name] of Object.entries(categoryNames)) {
      await this.page
        .getByRole('textbox', { name: `${language} Category Name` })
        .fill(name);
    }

    await this.saveCategoryButton.click();
  }

  async addNumberField(
    fieldText: string,
    questionId: string,
    minValue?: string,
    maxValue?: string
  ) {
    await this.addFieldButton.click();
    await this.numberFieldTypeButton.check();
    if (minValue !== undefined) {
      await this.page
        .getByRole('textbox', { name: 'Minimum Value' })
        .fill(minValue);
    }
    if (maxValue !== undefined) {
      await this.page
        .getByRole('textbox', { name: 'Maximum Value' })
        .fill(maxValue);
    }
    await this.fillFieldDetails(fieldText, questionId);
  }

  //multiple languages, required switch supported
  async addTextField(
    texts: string | Record<string, string>,
    questionId: string,
    required: boolean = false
  ) {
    await this.addFieldButton.click();
    await this.textFieldTypeButton.check();

    if (required) {
      await this.requiredSwitch.check();
    }

    const fieldTexts = typeof texts === 'string' ? { English: texts } : texts;

    for (const [language, text] of Object.entries(fieldTexts)) {
      await this.page
        .getByRole('textbox', { name: `${language} Field Text` })
        .fill(text);
    }

    await this.questionIdInput.fill(questionId);

    await this.saveFieldDetailsButton.click();
  }

  async addMultipleChoiceField(
    fieldText: string,
    questionId: string,
    options: string[] = []
  ) {
    await this.addFieldButton.click();
    await this.multipleChoiceFieldTypeButton.check();
    await this.fillOptions(options);
    await this.fillFieldDetails(fieldText, questionId);
  }

  async addMultiSelectField(
    fieldText: string,
    questionId: string,
    options: string[] = []
  ) {
    await this.addFieldButton.click();
    await this.multiSelectFieldTypeButton.check();
    await this.fillOptions(options);
    await this.fillFieldDetails(fieldText, questionId);
  }

  async addDateField(fieldText: string, questionId: string) {
    await this.addFieldButton.click();
    await this.dateFieldTypeButton.check();
    await this.fillFieldDetails(fieldText, questionId);
  }

  async selectViewLanguageOption(language: string) {
    await this.page.getByRole('combobox', { name: 'View Language' }).click();
    await this.page.getByRole('option', { name: language }).click();
  }

  async addSecondLanguage(language: string) {
    await this.languageInput.click();
    await this.page
      .getByRole('dialog')
      .getByRole('checkbox', { name: language })
      .check();
  }

  getAddFieldButtonForCategory(categoryName: string): Locator {
    return this.page
      .getByText(categoryName, { exact: true }) 
      .locator('xpath=..') 
      .locator('xpath=following-sibling::*[1]') 
      .getByRole('button', { name: 'Add Field' }); 
  }

  async addTextFieldToCategory(
    categoryName: string,
    fieldText: string,
    questionId: string
  ) {
    await this.getAddFieldButtonForCategory(categoryName).click();
    await this.textFieldTypeButton.check();
    await this.fillFieldDetails(fieldText, questionId);
  }

  async addMultiSelectFieldToCategory(
    categoryName: string,
    fieldText: string,
    questionId: string,
    options: string[] = []
  ) {
    await this.getAddFieldButtonForCategory(categoryName).click();
    await this.multiSelectFieldTypeButton.check();
    await this.fillOptions(options);
    await this.fillFieldDetails(fieldText, questionId);
  }
}
