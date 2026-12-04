from flask import Flask, render_template_string, request, redirect, url_for, make_response
import secrets
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
import os
import sys
from datetime import datetime, timedelta
from sqlalchemy import text

# 데이터베이스 객체 생성 (아직 앱과 연결되지 않음)
db = SQLAlchemy()



def safe_href(url) -> str:
    """
    템플릿 링크(href)용 url: http:// / https:// 로 시작하면 그대로, 그 외는 앞에 https:// 를 붙임
    - javascript:, data: 등 다른 스킴이 링크로 실행되지 않게 함 (https://javascript:... 는 실행되지 않음)
    - 사용: {{ row.url|safe_href }}
    """
    url = (url or '').strip()
    if not url:
        return ''
    if url.lower().startswith(('http://', 'https://')):
        return url
    return 'https://' + url


def create_app():
    app = Flask(__name__, instance_relative_config=True)
    app.jinja_env.filters['safe_href'] = safe_href
    CORS(app, supports_credentials=True)

    # ---------------------------------------------------------------------------
    # 3. Request 전처리 (기기 인증 검증)
    # ---------------------------------------------------------------------------
    @app.before_request
    def check_device_auth():
        # 로그인 페이지나 정적 파일(CSS 등) 접근 시에는 체크 건너뛰기
        print(f"request.endpoint : {request.endpoint}")
        if request.endpoint in ['loging_bp.login', 'static','textCatch.receive_message','textCatch.TextCatch','textCatch.textCatchApkVersion','textCatch.textCatchApkDownload','job_log_bp.job_log','survey_info_bp.survey_info_bare','job_log_bp.survey_marco','marco_phone_bp.marco_phone','marco_phone_bp.marco_phone_done','marco_qna_bp.marco_qna','marco_qna_bp.marco_qna_question','marco_qna_bp.marco_qna_file','marco_notice_bp.marco_notice_latest','marco_live_bp.marco_live_save','job_log_bp.survey_marco_check','survey_test_bp.survey_test_list','survey_test_bp.survey_test_page1','survey_test_bp.survey_test_page2','survey_test_bp.survey_test_done']:
            return

        # 브라우저 쿠키에서 device_token 가져오기
        token = request.cookies.get('device_token')

        if token:
            # MySQL DB에서 해당 토큰이 존재하고, 만료시간이 지나지 않았는지 확인
            # 쿠키값을 SQL에 직접 넣으면 주입 위험이 있어 바인딩 파라미터로 전달
            sql = """
            SELECT *
            FROM user_devices
            WHERE device_token = :token
            AND expires_at > NOW()
            LIMIT 1
            """

            result = db.session.execute(text(sql), {'token': token})
            device_record = [dict(row) for row in result.mappings()]

            # 유효한 기기 토큰이 DB에 있으면 통과 (자동 로그인 성립)
            if device_record:
                # (선택) g 객체 등에 로그인 사용자 정보를 보관할 수도 있습니다.
                return

        # 쿠키가 없거나 DB 인증에 실패하면 로그인 페이지로 리다이렉트
        return redirect('/login')

    
    @app.after_request
    def set_referrer_policy(response):
        response.headers["Referrer-Policy"] = 'no-referrer'
        return response  
    

    # config.py에서 설정을 로드합니다.
    app.config.from_object('config.DevelopmentConfig')
    # 개발 환경에서만 디버그 모드 활성화
    if app.config['DEBUG']:
        #print(f"DEBUG mode is ON. Database URI: {app.config['SQLALCHEMY_DATABASE_URI']}", file=sys.stderr)
        pass

    # 데이터베이스 객체와 앱 연결
    db.init_app(app)

    

    # api - start
    #from .apis.test import bp as test_api01_bp
    #app.register_blueprint(test_api01_bp, url_prefix='/api/test') # test  api 등록
    # api - end

    # routes - start
    from .routes.home import main_bp
    app.register_blueprint(main_bp) # test 화면

    #from .routes.nicon import nicon_bp
    #app.register_blueprint(nicon_bp) # nicon_bp 등록


    from .routes.survey_join import survey_join
    app.register_blueprint(survey_join) # survey_join 등록


    from .routes.survey_info import survey_info_bp
    app.register_blueprint(survey_info_bp) # survey_info_bp 등록

    from .routes.survey_words import survey_words_bp
    app.register_blueprint(survey_words_bp) # survey_words_bp 등록

    from .routes.target_words import target_words_bp
    app.register_blueprint(target_words_bp) # target_words_bp 등록

    from .routes.exception_list import exception_list_bp
    app.register_blueprint(exception_list_bp) # exception_list_bp 등록

    from .routes.job_log import job_log_bp
    app.register_blueprint(job_log_bp) # job_log_bp 등록


    from .routes.login import loging_bp
    app.register_blueprint(loging_bp) # 로그인 화면

    from .routes.textCatch import main_bp as textCatch_bp
    app.register_blueprint(textCatch_bp) # textCatch_bp 등록

    from .routes.marco_phone import marco_phone_bp
    app.register_blueprint(marco_phone_bp) # 전화번호별 매크로 작업 조회 (독립 화면, 메뉴 미등록)
    from .routes.marco_info_human import marco_info_human_bp
    app.register_blueprint(marco_info_human_bp) # 전화번호별 human 매크로 작업 조회 (/marco_phone 의 human 전용판, 로그인 필요·상단 메뉴 표시)

    from .routes.temp_marco import temp_marco_bp
    app.register_blueprint(temp_marco_bp) # 중복 등록 url 리스트 (temp_marco_info)

    from .routes.pickle_detail import pickle_detail_bp
    app.register_blueprint(pickle_detail_bp) # 작업상세 (marco_detail + marco_info)

    from .routes.marco_notice import marco_notice_bp
    app.register_blueprint(marco_notice_bp) # 피클 공지 (marco_notice 입력 + 이력, 로그인 필요)

    from .routes.marco_live import marco_live_bp
    app.register_blueprint(marco_live_bp) # 번호별 상태 (marco_live_info 조회, 로그인 필요) + 상태 등록 API /marco_live_info/save (로그인 제외)

    from .routes.marco_qna import marco_qna_bp
    app.register_blueprint(marco_qna_bp) # 피클 질문/답변 (marco_qna 전화번호 기준, 로그인 필요)

    from .routes.phone_stats import phone_stats_bp
    app.register_blueprint(phone_stats_bp) # 번호별 작업 통계 (marco_detail 전화번호별 집계, 로그인 필요)

    from .routes.survey_find import survey_find_bp
    app.register_blueprint(survey_find_bp) # 설문지 찾아보기 (/survey_marco/check 조회 화면, 로그인 필요)

    from .routes.survey_test import survey_test_bp
    app.register_blueprint(survey_test_bp) # 테스트용 설문 2종 (survey_test 저장, 로그인 불필요)

    # routes - end


    return app