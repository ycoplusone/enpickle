from sqlalchemy import text

from app import db


def only_digits(phone: str) -> str:
    """전화번호 숫자만 남김 (010-1234-5678 → 01012345678)"""
    return ''.join(ch for ch in (phone or '') if ch.isdigit())


def get_qna_list(phone: str = '', limit: int = 300):
    """
    피클 질문/답변 목록 (marco_qna)
    phone : 있으면 해당 전화번호만, 없으면 전체
    반환  : (rows, total, unanswered) 최신 순, 최대 limit 건
    """
    digits = only_digits(phone)
    where = "WHERE a.phone_number = :phone" if digits else ""
    params = {'phone': digits}

    stat = db.session.execute(text(f"""
        SELECT COUNT(*) AS total
             , SUM(CASE WHEN a.a_ask IS NULL OR TRIM(a.a_ask) = '' THEN 1 ELSE 0 END) AS unanswered
        FROM marco_qna a
        {where}
    """), params).mappings().first()

    rows = db.session.execute(text(f"""
        SELECT a.seq
             , a.phone_number
             , a.url
             , a.p_qution
             , a.a_ask
             , a.created_at
             , a.file_name_1
             , a.file_name_2
             , a.file_name_3
        FROM marco_qna a
        {where}
        ORDER BY a.seq DESC
        LIMIT :limit
    """), {**params, 'limit': limit}).mappings().all()

    return rows, int(stat['total'] or 0), int(stat['unanswered'] or 0)


def add_question(phone: str, question: str, url: str = None) -> bool:
    """질문 등록. 등록 시각은 NOW()"""
    digits = only_digits(phone)
    question = (question or '').strip()
    if not digits or not question:
        return False
    db.session.execute(text("""
        INSERT INTO marco_qna (phone_number, url, p_qution, created_at)
        VALUES (:phone, :url, :question, NOW())
    """), {'phone': digits, 'url': (url or '').strip() or None, 'question': question})
    db.session.commit()
    return True


def set_answer(seq: int, answer: str) -> bool:
    """
    답변 등록 (a_ask)
    - 아직 답변이 없는 질문에만 등록 (이미 답변된 건은 덮어쓰지 않음)
    반환 : 등록했으면 True
    """
    answer = (answer or '').strip()
    if not seq or not answer:
        return False
    result = db.session.execute(text("""
        UPDATE marco_qna
        SET a_ask = :answer
        WHERE seq = :seq
          AND (a_ask IS NULL OR TRIM(a_ask) = '')
    """), {'seq': seq, 'answer': answer})
    db.session.commit()
    return result.rowcount > 0


def get_receiver_list() -> list:
    """
    관리자 질문 배포 대상 (received_phone_list.receiver)
    순서 : 그룹 번호 → 본회선(Y) 먼저 → 번호 (수신 번호 관리 화면과 같은 순서)
    반환 : 숫자만 남긴 전화번호 리스트 (중복·빈 값 제외)
    """
    rows = db.session.execute(text("""
        SELECT receiver
        FROM received_phone_list
        WHERE COALESCE(TRIM(receiver), '') != ''
        ORDER BY CAST(group_id AS UNSIGNED), group_id, main_yn DESC, receiver
    """)).all()
    phones, seen = [], set()
    for (receiver,) in rows:
        digits = only_digits(receiver)
        if digits and digits not in seen:
            seen.add(digits)
            phones.append(digits)
    return phones


def add_bulk_qna(phones: list, question: str, answer: str, file_names: list) -> int:
    """
    관리자 질문 일괄 배포 : 번호마다 질문 + 답변 + 첨부파일 1~3 을 한 번에 등록
    file_names : 번호 순서와 같은 길이의 [(file1, file2, file3), ...] (없으면 None)
    반환 : 등록 건수 (한 트랜잭션, 실패 시 전체 롤백)
    """
    params = [{
        'phone': phone,
        'question': question,
        'answer': answer,
        'f1': files[0], 'f2': files[1], 'f3': files[2],
    } for phone, files in zip(phones, file_names)]
    if not params:
        return 0
    try:
        db.session.execute(text("""
            INSERT INTO marco_qna (phone_number, url, p_qution, a_ask, file_name_1, file_name_2, file_name_3, created_at)
            VALUES (:phone, NULL, :question, :answer, :f1, :f2, :f3, NOW())
        """), params)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise
    return len(params)


def get_qna_files(seq: int):
    """질문 1건의 첨부파일명 (file_name_1~3). 없는 질문이면 None"""
    row = db.session.execute(text("""
        SELECT file_name_1, file_name_2, file_name_3 FROM marco_qna WHERE seq = :seq
    """), {'seq': seq}).first()
    return list(row) if row else None


def update_answer(seq: int, answer: str) -> bool:
    """답변 등록/수정 (빈 값이면 NULL → 답변 대기). 반환 : 대상 질문이 있으면 True"""
    answer = (answer or '').strip() or None
    result = db.session.execute(text("""
        UPDATE marco_qna SET a_ask = :answer WHERE seq = :seq
    """), {'seq': seq, 'answer': answer})
    db.session.commit()
    # 값이 그대로면 MySQL rowcount 가 0 일 수 있으므로 존재 여부로 판단
    return result.rowcount > 0 or get_qna_files(seq) is not None


def set_qna_file(seq: int, slot: int, name: str = None):
    """파일{slot} (file_name_1~3) 지정, name=None 이면 첨부 해제"""
    if slot not in (1, 2, 3):
        raise ValueError('slot 은 1~3')
    db.session.execute(text(f"""
        UPDATE marco_qna SET file_name_{slot} = :name WHERE seq = :seq
    """), {'seq': seq, 'name': name})
    db.session.commit()


def is_file_used(name: str) -> bool:
    """다른 질문이 아직 이 파일을 쓰는지 (교체·삭제 후 실제 파일 정리 판단용)"""
    return db.session.execute(text("""
        SELECT 1 FROM marco_qna
        WHERE file_name_1 = :n OR file_name_2 = :n OR file_name_3 = :n
        LIMIT 1
    """), {'n': name}).first() is not None
