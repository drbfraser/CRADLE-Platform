import { WorkflowVariable } from 'src/shared/api';
import {
  genericVariableBlockType,
  groupVariablesBySource,
  sortedSourceKeys,
  variableSourceLabel,
} from './variableGrouping';

function buildVariableCategories(variables: WorkflowVariable[]) {
  const sourceGroups = groupVariablesBySource(variables);

  return sortedSourceKeys(sourceGroups).map((sourceKey) => ({
    kind: 'category',
    name: `${variableSourceLabel(sourceKey)} info`,
    colour: '20',
    contents: [{ kind: 'block', type: genericVariableBlockType(sourceKey) }],
  }));
}

export function buildToolboxConfig(variables: WorkflowVariable[]) {
  const variableCategories = buildVariableCategories(variables);

  const compareAndLogicCategory = {
    kind: 'category',
    name: 'Comparisons and Logic',
    colour: '120',
    contents: [
      { kind: 'block', type: 'logic_op' },
      { kind: 'block', type: 'logic_negate' },
      { kind: 'block', type: 'generic_comparison' },
      { kind: 'block', type: 'string_op' },
    ],
  };

  return {
    kind: 'categoryToolbox',
    contents: [
      compareAndLogicCategory,
      {
        kind: 'category',
        name: 'Variables',
        colour: '265',
        contents: [
          ...variableCategories,
          {
            kind: 'category',
            name: 'Vitals Collection',
            colour: '20',
            contents: [
              {
                kind: 'block',
                type: 'vital_collection',
              },
            ],
          },
          {
            kind: 'category',
            name: 'Pregnancy Collection',
            colour: '20',
            contents: [
              {
                kind: 'block',
                type: 'pregnancy_collection',
              },
            ],
          },
          {
            kind: 'category',
            name: 'Referral Collection',
            colour: '20',
            contents: [
              {
                kind: 'block',
                type: 'referral_collection',
              },
            ],
          },
          {
            kind: 'category',
            name: 'Assessment Collection',
            colour: '20',
            contents: [
              {
                kind: 'block',
                type: 'assessment_collection',
              },
            ],
          },
          {
            kind: 'category',
            name: 'Medical Collection',
            colour: '20',
            contents: [
              {
                kind: 'block',
                type: 'medical_record_collection',
              },
            ],
          },
          {
            kind: 'category',
            name: 'Drug Collection',
            colour: '20',
            contents: [
              {
                kind: 'block',
                type: 'drug_record_collection',
              },
            ],
          },
        ],
      },
      {
        kind: 'category',
        name: 'Values',
        colour: '160',
        contents: [
          { kind: 'block', type: 'number_value' },
          { kind: 'block', type: 'string_value' },
          { kind: 'block', type: 'boolean_value' },
          { kind: 'block', type: 'date_value' },
        ],
      },
    ],
  };
}
