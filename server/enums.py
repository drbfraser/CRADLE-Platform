from enum import Enum

# To add a table to db, make a new class
# create a migration: flask db migrate
# apply the migration: flask db upgrade

#
# ENUMS CLASSES
#


class EnumWithList(Enum):
    @classmethod
    def listNames(cls):
        """Return a list of all member names in this enum."""
        return [e.name for e in cls]

    @classmethod
    def listValues(cls):
        """Return a list of all member values in this enum."""
        return [e.value for e in cls]


class StrEnum(str, Enum):
    def __str__(self) -> str:
        """Return the enum member's string value."""
        return self.value


class RoleEnum(StrEnum):
    VHT = "VHT"
    HCW = "HCW"
    ADMIN = "ADMIN"
    CHO = "CHO"


class SexEnum(StrEnum):
    MALE = "MALE"
    FEMALE = "FEMALE"
    OTHER = "OTHER"


class TrafficLightEnum(StrEnum):
    NONE = "NONE"
    GREEN = "GREEN"
    YELLOW_UP = "YELLOW_UP"
    YELLOW_DOWN = "YELLOW_DOWN"
    RED_UP = "RED_UP"
    RED_DOWN = "RED_DOWN"


class FacilityTypeEnum(StrEnum):
    HCF_2 = "HCF_2"
    HCF_3 = "HCF_3"
    HCF_4 = "HCF_4"
    HOSPITAL = "HOSPITAL"


class QuestionTypeEnum(EnumWithList):
    INTEGER = "INTEGER"
    DECIMAL = "DECIMAL"
    STRING = "STRING"
    MULTIPLE_CHOICE = "MULTIPLE_CHOICE"
    MULTIPLE_SELECT = "MULTIPLE_SELECT"
    DATE = "DATE"
    TIME = "TIME"
    DATETIME = "DATETIME"
    CATEGORY = "CATEGORY"


class QRelationalEnum(StrEnum):
    LARGER_THAN = "LARGER_THAN"
    SMALLER_THAN = "SMALLER_THAN"
    EQUAL_TO = "EQUAL_TO"
    CONTAINS = "CONTAINS"


class ContentTypeEnum(EnumWithList):
    JSON = "application/json"
    CSV = "text/csv"


class HTTPMethodEnum(StrEnum):
    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    DELETE = "DELETE"


class WorkflowStatusEnum(StrEnum):
    PENDING = "Pending"
    ACTIVE = "Active"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"


class WorkflowStepStatusEnum(StrEnum):
    PENDING = "Pending"
    ACTIVE = "Active"
    COMPLETED = "Completed"
    CANCELLED = "Cancelled"


class WorkflowVariableTypeEnum(StrEnum):
    INTEGER = "integer"
    DOUBLE = "double"
    STRING = "string"
    DATE = "date"
    BOOLEAN = "boolean"
    COLLECTION = "collection"


class WorkflowInstanceDataFieldTypeEnum(StrEnum):
    INTEGER = "integer"
    DOUBLE = "double"
    STRING = "string"
    DATE = "date"
    BOOLEAN = "boolean"


class ValidationRuleTypeEnum(StrEnum):
    AGE_MATCHES_DATE = "AGE_MATCHES_DATE"
