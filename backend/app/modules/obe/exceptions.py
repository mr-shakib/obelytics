from fastapi import HTTPException, status


class POVersionNotFoundError(HTTPException):
    def __init__(self):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail="PO version not found")


class POVersionConflictError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="A PO version with this name already exists",
        )


class PONotFoundError(HTTPException):
    def __init__(self):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail="Program outcome not found")


class POArchivedError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="Program outcome is already archived",
        )


class POHasActiveMappingsError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot archive: PO is referenced in mapping entries",
        )


class POCodeConflictError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="A program outcome with this code already exists for this program",
        )


class CONotFoundError(HTTPException):
    def __init__(self):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail="Course outcome not found")


class COStateError(HTTPException):
    def __init__(self, detail: str):
        super().__init__(status_code=status.HTTP_409_CONFLICT, detail=detail)


class CONotEditableError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="Course outcome cannot be edited in its current state",
        )


class MappingSetNotFoundError(HTTPException):
    def __init__(self):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail="Mapping set not found")


class MappingSetPublishedError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="Mapping set is already published",
        )


class MappingEntryConflictError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="Mapping entry already exists",
        )


class MappingEntryWeightError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Weight must be 1, 2, or 3",
        )


class SubMappingNotFoundError(HTTPException):
    def __init__(self):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail="Mapping not found")


class SubMappingConflictError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="Mapping already exists",
        )


class SubMappingNotApprovableError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot approve mapping in current CO state",
        )


class MappingSetValidationError(HTTPException):
    def __init__(self, issues: list[dict]):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "message": "CO-PO mapping has unresolved CEP/CEA requirements",
                "issues": issues,
            },
        )


class MissionNotFoundError(HTTPException):
    def __init__(self):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found")


class MissionCodeConflictError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="A mission with this code already exists for this program",
        )


class MissionArchivedError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="Mission is already archived",
        )


class PEONotFoundError(HTTPException):
    def __init__(self):
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail="PEO not found")


class PEOCodeConflictError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="A PEO with this code already exists for this program",
        )


class PEOArchivedError(HTTPException):
    def __init__(self):
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            detail="PEO is already archived",
        )


class COMappedToSeveralPOsError(HTTPException):
    """A course outcome maps to exactly one program outcome."""

    def __init__(self, co_ids: list[str]):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "co_maps_to_one_po",
                "message": "Each course outcome maps to one program outcome only.",
                "course_outcome_ids": co_ids,
            },
        )
