"""services/errors.py — 服務層共用的例外類型。"""


class ValidationError(Exception):
    """使用者輸入不符合業務規則（例如「發現缺失」未填改善期限）。"""


class ConflictError(Exception):
    """樂觀鎖衝突：其他同仁已更新同一筆資料，需重新整理後再編輯。"""
