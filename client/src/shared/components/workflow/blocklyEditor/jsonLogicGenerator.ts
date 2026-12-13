import * as Blockly from 'blockly';
import { getPrimaryConditionBlock } from './blocklyWorkspaceUtils';
import {
  VITAL_COLLECTION_TAG_MAP,
  PREGNANCY_COLLECTION_TAG_MAP,
  REFERRAL_COLLECTION_TAG_MAP,
  ASSESSMENT_COLLECTION_TAG_MAP,
  MEDICAL_RECORD_COLLECTION_TAG_MAP,
  DRUG_RECORD_COLLECTION_TAG_MAP,
} from './blocks';

export const jsonLogicGenerator = new Blockly.Generator('JSON_LOGIC');

function generateComparison(
  block: Blockly.Block,
  leftInput: string,
  rightInput: string
): [string, number] {
  const op = block.getFieldValue('OP');
  const left = jsonLogicGenerator.valueToCode(block, leftInput, 0) || 'null';
  const right = jsonLogicGenerator.valueToCode(block, rightInput, 0) || 'null';
  const result = { [op]: [JSON.parse(left), JSON.parse(right)] };
  return [JSON.stringify(result), 0];
}

function variableBlockGenerator(block: Blockly.Block): [string, number] {
  const varName = block.getFieldValue('VAR_NAME');
  return [JSON.stringify({ var: varName }), 0];
}

jsonLogicGenerator.forBlock['enum_value'] = function (block) {
  const value = block.getFieldValue('VALUE');
  return [JSON.stringify(value), 0];
};

export function ensureVariableBlockGenerator(blockType: string): void {
  if (!jsonLogicGenerator.forBlock[blockType]) {
    jsonLogicGenerator.forBlock[blockType] = variableBlockGenerator;
  }
}

jsonLogicGenerator.forBlock['number_value'] = function (block) {
  const num = block.getFieldValue('NUM');
  return [JSON.stringify(num), 0];
};

jsonLogicGenerator.forBlock['string_value'] = function (block) {
  const text = block.getFieldValue('TEXT');
  return [JSON.stringify(text), 0];
};

jsonLogicGenerator.forBlock['boolean_value'] = function (block) {
  const val = block.getFieldValue('BOOL');
  return [JSON.stringify(val === 'TRUE'), 0];
};

jsonLogicGenerator.forBlock['date_value'] = function (block) {
  const date = block.getFieldValue('DATE');
  return [JSON.stringify({ date: date }), 0];
};

jsonLogicGenerator.forBlock['generic_comparison'] = function (block) {
  return generateComparison(block, 'LEFT', 'RIGHT');
};

jsonLogicGenerator.forBlock['string_op'] = function (block) {
  const op = block.getFieldValue('OP');
  const haystack =
    jsonLogicGenerator.valueToCode(block, 'HAYSTACK', 0) || 'null';

  if (op === 'length') {
    return [JSON.stringify({ length: [JSON.parse(haystack)] }), 0];
  }

  const needle = jsonLogicGenerator.valueToCode(block, 'NEEDLE', 0) || 'null';
  const caseInsensitive = block.getFieldValue('CASE') === 'INSENSITIVE';
  const result = {
    [op]: [JSON.parse(haystack), JSON.parse(needle), caseInsensitive],
  };
  return [JSON.stringify(result), 0];
};

jsonLogicGenerator.forBlock['logic_op'] = function (block) {
  const op = block.getFieldValue('OP');
  const args = block.inputList
    .filter((input) => input.name.startsWith('ARG'))
    .map((input) =>
      JSON.parse(jsonLogicGenerator.valueToCode(block, input.name, 0) || 'null')
    );
  const result = { [op]: args };
  return [JSON.stringify(result), 0];
};

jsonLogicGenerator.forBlock['logic_negate'] = function (block) {
  const value = jsonLogicGenerator.valueToCode(block, 'VALUE', 0) || 'null';
  const result = { '!': JSON.parse(value) };
  return [JSON.stringify(result), 0];
};

jsonLogicGenerator.forBlock['vital_collection'] = function (block) {
  const field = block.getFieldValue('FIELD');
  const reading = Number(block.getFieldValue('READING'));

  const baseTag = VITAL_COLLECTION_TAG_MAP[field];

  if (!baseTag) {
    return ['null', 0];
  }

  const readingPrefix = `vitals[-${reading}]`;

  const variable = baseTag.replace('vitals[latest]', readingPrefix);

  return [JSON.stringify({ var: variable }), 0];
};

jsonLogicGenerator.forBlock['pregnancy_collection'] = function (block) {
  const field = block.getFieldValue('FIELD');
  const pregnancy = Number(block.getFieldValue('PREGNANCY'));

  const baseTag = PREGNANCY_COLLECTION_TAG_MAP[field];

  if (!baseTag) {
    return ['null', 0];
  }

  const pregnancyPrefix = `pregnancies[-${pregnancy}]`;

  const variable = baseTag.replace('pregnancies[latest]', pregnancyPrefix);

  return [JSON.stringify({ var: variable }), 0];
};

export function workspaceToJsonLogic(
  workspace: Blockly.Workspace
): string | null {
  const rootBlock = getPrimaryConditionBlock(workspace);
  if (!rootBlock) return null;

  const code = jsonLogicGenerator.blockToCode(rootBlock);
  const codeStr = Array.isArray(code) ? code[0] : code;
  console.log('workspaceToJsonLogic', codeStr);
  return codeStr || null;
}

jsonLogicGenerator.forBlock['referral_collection'] = function (block) {
  const field = block.getFieldValue('FIELD');
  const referral = Number(block.getFieldValue('REFERRAL'));

  const baseTag = REFERRAL_COLLECTION_TAG_MAP[field];

  if (!baseTag) {
    return ['null', 0];
  }

  const referralPrefix = `referrals[-${referral}]`;

  const variable = baseTag.replace('referrals[latest]', referralPrefix);

  return [JSON.stringify({ var: variable }), 0];
};

jsonLogicGenerator.forBlock['assessment_collection'] = function (block) {
  const field = block.getFieldValue('FIELD');
  const assessment = Number(block.getFieldValue('ASSESSMENT'));

  const baseTag = ASSESSMENT_COLLECTION_TAG_MAP[field];

  if (!baseTag) {
    return ['null', 0];
  }

  const assessmentPrefix = `assessments[-${assessment}]`;

  const variable = baseTag.replace('assessments[latest]', assessmentPrefix);

  return [JSON.stringify({ var: variable }), 0];
};

jsonLogicGenerator.forBlock['medical_record_collection'] = function (block) {
  const field = block.getFieldValue('FIELD');
  const record = Number(block.getFieldValue('RECORD'));

  const baseTag = MEDICAL_RECORD_COLLECTION_TAG_MAP[field];

  if (!baseTag) {
    return ['null', 0];
  }

  const recordPrefix = `medical_records[-${record}]`;

  const variable = baseTag.replace('medical_records[latest]', recordPrefix);

  return [JSON.stringify({ var: variable }), 0];
};

jsonLogicGenerator.forBlock['drug_record_collection'] = function (block) {
  const field = block.getFieldValue('FIELD');
  const record = Number(block.getFieldValue('RECORD'));

  const baseTag = DRUG_RECORD_COLLECTION_TAG_MAP[field];

  if (!baseTag) {
    return ['null', 0];
  }

  const recordPrefix = `drug_records[-${record}]`;

  const variable = baseTag.replace('drug_records[latest]', recordPrefix);

  return [JSON.stringify({ var: variable }), 0];
};

const METADATA_KEYS = new Set([
  'name',
  'label',
  'id',
  'description',
  'comment',
  'notes',
  'enabled',
  'version',
]);

const CUSTOM_STRING_OPS = new Set([
  'contains',
  'startsWith',
  'endsWith',
  'length',
]);

export function stripRuleMetadata(rule: unknown): unknown {
  if (typeof rule !== 'object' || rule === null || Array.isArray(rule)) {
    return rule;
  }
  const obj = rule as Record<string, unknown>;
  const logicOnly = Object.fromEntries(
    Object.entries(obj).filter(([key]) => !METADATA_KEYS.has(key))
  );
  return Object.keys(logicOnly).length === 1 ? logicOnly : obj;
}

export function validateJsonLogic(rule: unknown, isRoot = false): boolean {
  const logicRule = stripRuleMetadata(rule);
  if (logicRule === null || logicRule === undefined) return false;
  if (typeof logicRule === 'number') return !isRoot;
  if (typeof logicRule === 'string') return !isRoot;
  if (typeof logicRule === 'boolean') return true;
  if (typeof logicRule === 'object' && 'var' in (logicRule as object))
    return !isRoot;

  if (typeof logicRule === 'object') {
    const entries = Object.entries(logicRule as Record<string, unknown>);
    if (entries.length !== 1) return false;
    const [operator, args] = entries[0];
    if (CUSTOM_STRING_OPS.has(operator)) {
      if (!Array.isArray(args)) return false;
      if (operator === 'length') {
        return args.length === 1 && validateJsonLogic(args[0]);
      }
      return (
        args.length >= 2 &&
        args.slice(0, 2).every((arg) => validateJsonLogic(arg)) &&
        (args.length === 2 ||
          (args.length === 3 && typeof args[2] === 'boolean'))
      );
    }
    if (Array.isArray(args)) return args.every((arg) => validateJsonLogic(arg));
    return validateJsonLogic(args);
  }
  return false;
}
