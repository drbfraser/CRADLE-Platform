import * as Blockly from 'blockly';
import { WorkflowVariable } from 'src/shared/api';
import {
  blocklyTypeFromVariableType,
  syncGenericCompareTypes,
  setEnumOptions,
  type LogicOpBlock,
  VITAL_COLLECTION_TAG_MAP,
  PREGNANCY_COLLECTION_TAG_MAP,
  REFERRAL_COLLECTION_TAG_MAP,
  ASSESSMENT_COLLECTION_TAG_MAP,
  MEDICAL_RECORD_COLLECTION_TAG_MAP,
  DRUG_RECORD_COLLECTION_TAG_MAP,
} from './blocks';
import { getNextTopBlockPosition } from './blocklyWorkspaceUtils';
import { resolveVariableBlockType } from './variableGrouping';

const COMPARISON_OPS = ['<', '>', '==', '<=', '>=', '!='];
const STRING_OPS = ['contains', 'startsWith', 'endsWith'];

function extractVarTag(varValue: unknown): string | null {
  if (typeof varValue === 'string') return varValue;
  if (Array.isArray(varValue) && typeof varValue[0] === 'string') {
    return varValue[0];
  }
  return null;
}

export function loadJsonLogicToWorkspace(
  workspace: Blockly.WorkspaceSvg,
  jsonLogicStr: string,
  variables: WorkflowVariable[] = []
): void {
  workspace.clear();

  let rule: unknown;
  try {
    rule = JSON.parse(jsonLogicStr);
  } catch {
    return;
  }

  const tagToType = new Map(
    variables.map((v) => [v.tag, blocklyTypeFromVariableType(v.type)])
  );

  const block = createBlockFromRule(workspace, rule, tagToType, variables);
  if (block) {
    block.moveBy(20, 20);
  }
}

export function appendJsonLogicToWorkspace(
  workspace: Blockly.WorkspaceSvg,
  jsonLogicStr: string,
  variables: WorkflowVariable[] = []
): boolean {
  let rule: unknown;
  try {
    rule = JSON.parse(jsonLogicStr);
  } catch {
    return false;
  }

  const tagToType = new Map(
    variables.map((v) => [v.tag, blocklyTypeFromVariableType(v.type)])
  );

  const { x, y } = getNextTopBlockPosition(workspace);
  const block = createBlockFromRule(workspace, rule, tagToType, variables);
  if (!block) return false;

  block.moveBy(x, y);
  return true;
}

function connectValueBlock(
  parent: Blockly.BlockSvg,
  inputName: string,
  child: Blockly.BlockSvg | null
): void {
  if (!child) return;
  parent.getInput(inputName)?.connection?.connect(child.outputConnection!);
}

function createComparisonBlock(
  workspace: Blockly.WorkspaceSvg,
  op: string,
  args: unknown[],
  tagToType: Map<string, string | null>,
  variables: WorkflowVariable[]
): Blockly.BlockSvg {
  const block = workspace.newBlock('generic_comparison');
  block.initSvg();
  block.render();

  const leftBlock = createBlockFromRule(
    workspace,
    args[0],
    tagToType,
    variables
  );

  let rightBlock: Blockly.BlockSvg | null;

  const leftRule = args[0] as Record<string, unknown>;

  const tag =
    typeof leftRule === 'object' && leftRule !== null && 'var' in leftRule
      ? extractVarTag(leftRule.var)
      : null;

  let variable = variables.find((v) => v.tag === tag);

  if (!variable && tag?.match(/^vitals\[-\d+\]\.(.+)$/)) {
    const field = tag.match(/^vitals\[-\d+\]\.(.+)$/)?.[1];

    const metadataTag = field ? VITAL_COLLECTION_TAG_MAP[field] : undefined;

    variable = metadataTag
      ? variables.find((v) => v.tag === metadataTag)
      : undefined;
  }

  if (variable?.allowedValues?.length && typeof args[1] === 'string') {
    const enumBlock = workspace.newBlock('enum_value');

    setEnumOptions(enumBlock, variable.allowedValues);

    const savedValue = String(args[1]);

    const matchedValue = variable.allowedValues.find(
      (v) => v.toLowerCase() === savedValue.toLowerCase()
    );

    if (matchedValue) {
      enumBlock.setFieldValue(matchedValue, 'VALUE');
    }

    enumBlock.initSvg();
    enumBlock.render();

    rightBlock = enumBlock;
  } else {
    rightBlock = createBlockFromRule(workspace, args[1], tagToType, variables);
  }

  connectValueBlock(block, 'LEFT', leftBlock);
  connectValueBlock(block, 'RIGHT', rightBlock);
  syncGenericCompareTypes(block);
  block.setFieldValue(op, 'OP');
  return block;
}

function createStringOpBlock(
  workspace: Blockly.WorkspaceSvg,
  op: string,
  args: unknown[],
  tagToType: Map<string, string | null>,
  variables: WorkflowVariable[]
): Blockly.BlockSvg {
  const block = workspace.newBlock('string_op');
  block.setFieldValue(op, 'OP');
  block.initSvg();
  block.render();
  (
    block as Blockly.BlockSvg & { onchange?: (this: Blockly.Block) => void }
  ).onchange?.call(block);

  if (op === 'length') {
    const haystackBlock = createBlockFromRule(
      workspace,
      Array.isArray(args) ? args[0] : args,
      tagToType,
      variables
    );
    connectValueBlock(block, 'HAYSTACK', haystackBlock);
    return block;
  }

  const [haystackRule, needleRule, caseInsensitive] = args;
  const haystackBlock = createBlockFromRule(
    workspace,
    haystackRule,
    tagToType,
    variables
  );
  const needleBlock = createBlockFromRule(
    workspace,
    needleRule,
    tagToType,
    variables
  );
  connectValueBlock(block, 'HAYSTACK', haystackBlock);
  connectValueBlock(block, 'NEEDLE', needleBlock);
  block.setFieldValue(caseInsensitive ? 'INSENSITIVE' : 'SENSITIVE', 'CASE');
  return block;
}

function createBlockFromRule(
  workspace: Blockly.WorkspaceSvg,
  rule: unknown,
  tagToType: Map<string, string | null>,
  variables: WorkflowVariable[]
): Blockly.BlockSvg | null {
  if (rule === null || rule === undefined) return null;

  if (typeof rule === 'number') {
    const block = workspace.newBlock('number_value');
    block.setFieldValue(rule, 'NUM');
    block.initSvg();
    block.render();
    return block;
  }

  if (typeof rule === 'string') {
    if (/^\d{4}-\d{2}-\d{2}$/.test(rule)) {
      const block = workspace.newBlock('date_value');
      block.setFieldValue(rule, 'DATE');
      block.initSvg();
      block.render();
      return block;
    }
    const block = workspace.newBlock('string_value');
    block.setFieldValue(rule, 'TEXT');
    block.initSvg();
    block.render();
    return block;
  }

  if (typeof rule === 'boolean') {
    const block = workspace.newBlock('boolean_value');
    block.setFieldValue(rule ? 'TRUE' : 'FALSE', 'BOOL');
    block.initSvg();
    block.render();
    return block;
  }

  if (typeof rule !== 'object') return null;
  const ruleObj = rule as Record<string, unknown>;

  if ('date' in ruleObj) {
    const block = workspace.newBlock('date_value');
    block.setFieldValue(String(ruleObj.date), 'DATE');
    block.initSvg();
    block.render();
    return block;
  }

  if ('var' in ruleObj) {
    const tag = extractVarTag(ruleObj.var);
    if (!tag) {
      // Malformed var reference — leave the input empty
      return null;
    }

    const VitalCollectionMatch = tag.match(/^vitals\[-(\d+)\]\.(.+)$/);

    if (VitalCollectionMatch) {
      const [, reading] = VitalCollectionMatch;

      const field = Object.entries(VITAL_COLLECTION_TAG_MAP).find(
        ([, backendTag]) =>
          backendTag.replace('vitals[latest]', `vitals[-${reading}]`) === tag
      )?.[0];

      if (!field) {
        return null;
      }

      const block = workspace.newBlock('vital_collection');

      block.initSvg();
      block.render();

      block.setFieldValue(field, 'FIELD');
      block.setFieldValue(reading, 'READING');

      return block;
    }

    const PregnancyCollectionMatch = tag.match(/^pregnancies\[-(\d+)\]\.(.+)$/);

    if (PregnancyCollectionMatch) {
      const [, pregnancy] = PregnancyCollectionMatch;

      const field = Object.entries(PREGNANCY_COLLECTION_TAG_MAP).find(
        ([, backendTag]) =>
          backendTag.replace(
            'pregnancies[latest]',
            `pregnancies[-${pregnancy}]`
          ) === tag
      )?.[0];

      if (!field) {
        return null;
      }

      const block = workspace.newBlock('pregnancy_collection');

      block.initSvg();
      block.render();

      block.setFieldValue(field, 'FIELD');
      block.setFieldValue(pregnancy, 'PREGNANCY');

      return block;
    }

    const ReferralCollectionMatch = tag.match(/^referrals\[-(\d+)\]\.(.+)$/);

    if (ReferralCollectionMatch) {
      const [, referral] = ReferralCollectionMatch;

      const field = Object.entries(REFERRAL_COLLECTION_TAG_MAP).find(
        ([, backendTag]) =>
          backendTag.replace('referrals[latest]', `referrals[-${referral}]`) ===
          tag
      )?.[0];

      if (!field) {
        return null;
      }

      const block = workspace.newBlock('referral_collection');

      block.initSvg();
      block.render();

      block.setFieldValue(field, 'FIELD');
      block.setFieldValue(referral, 'REFERRAL');

      return block;
    }

    const AssessmentCollectionMatch = tag.match(
      /^assessments\[-(\d+)\]\.(.+)$/
    );

    if (AssessmentCollectionMatch) {
      const [, assessment] = AssessmentCollectionMatch;

      const field = Object.entries(ASSESSMENT_COLLECTION_TAG_MAP).find(
        ([, backendTag]) =>
          backendTag.replace(
            'assessments[latest]',
            `assessments[-${assessment}]`
          ) === tag
      )?.[0];

      if (!field) {
        return null;
      }

      const block = workspace.newBlock('assessment_collection');

      block.initSvg();
      block.render();

      block.setFieldValue(field, 'FIELD');
      block.setFieldValue(assessment, 'ASSESSMENT');

      return block;
    }

    const MedicalRecordCollectionMatch = tag.match(
      /^medical_records\[-(\d+)\]\.(.+)$/
    );

    if (MedicalRecordCollectionMatch) {
      const [, record] = MedicalRecordCollectionMatch;

      const field = Object.entries(MEDICAL_RECORD_COLLECTION_TAG_MAP).find(
        ([, backendTag]) =>
          backendTag.replace(
            'medical_records[latest]',
            `medical_records[-${record}]`
          ) === tag
      )?.[0];

      if (!field) {
        return null;
      }

      const block = workspace.newBlock('medical_record_collection');

      block.initSvg();
      block.render();

      block.setFieldValue(field, 'FIELD');
      block.setFieldValue(record, 'RECORD');

      return block;
    }

    const DrugRecordCollectionMatch = tag.match(
      /^drug_records\[-(\d+)\]\.(.+)$/
    );

    if (DrugRecordCollectionMatch) {
      const [, record] = DrugRecordCollectionMatch;

      const field = Object.entries(DRUG_RECORD_COLLECTION_TAG_MAP).find(
        ([, backendTag]) =>
          backendTag.replace(
            'drug_records[latest]',
            `drug_records[-${record}]`
          ) === tag
      )?.[0];

      if (!field) {
        return null;
      }

      const block = workspace.newBlock('drug_record_collection');

      block.initSvg();
      block.render();

      block.setFieldValue(field, 'FIELD');
      block.setFieldValue(record, 'RECORD');

      return block;
    }

    if (!tagToType.has(tag)) {
      // Variable was removed from the form so show it in a red placeholder so the
      // user knows to delete or replace it before saving.
      const block = workspace.newBlock('app_variable_missing');
      block.setFieldValue(tag, 'VAR_NAME');
      block.initSvg();
      block.render();
      return block;
    }
    const blockType = resolveVariableBlockType(tag, variables);
    const block = workspace.newBlock(blockType);
    block.setFieldValue(tag, 'VAR_NAME');
    block.initSvg();
    block.render();
    return block;
  }

  if ('length' in ruleObj) {
    return createStringOpBlock(
      workspace,
      'length',
      ruleObj.length as unknown[],
      tagToType,
      variables
    );
  }

  for (const op of STRING_OPS) {
    if (op in ruleObj) {
      return createStringOpBlock(
        workspace,
        op,
        ruleObj[op] as unknown[],
        tagToType,
        variables
      );
    }
  }

  for (const op of COMPARISON_OPS) {
    if (op in ruleObj) {
      return createComparisonBlock(
        workspace,
        op,
        ruleObj[op] as unknown[],
        tagToType,
        variables
      );
    }
  }

  for (const op of ['and', 'or']) {
    if (op in ruleObj) {
      const args = ruleObj[op] as unknown[];
      if (args.length >= 2) {
        const block = workspace.newBlock('logic_op') as Blockly.BlockSvg &
          LogicOpBlock;
        block.setFieldValue(op, 'OP');
        block.itemCount_ = args.length;
        block.updateShape_();
        block.initSvg();
        block.render();

        args.forEach((arg, i) => {
          const child = createBlockFromRule(
            workspace,
            arg,
            tagToType,
            variables
          );
          connectValueBlock(block, `ARG${i}`, child);
        });
        return block;
      }
    }
  }

  if ('!' in ruleObj) {
    const block = workspace.newBlock('logic_negate');
    block.initSvg();
    block.render();
    const valueBlock = createBlockFromRule(
      workspace,
      ruleObj['!'],
      tagToType,
      variables
    );
    connectValueBlock(block, 'VALUE', valueBlock);
    return block;
  }

  return null;
}
