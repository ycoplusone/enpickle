from flask import Blueprint, render_template

survey_find_bp = Blueprint('survey_find_bp', __name__)


@survey_find_bp.route('/survey_find', methods=['GET'])
def survey_find():
    """설문지 찾아보기: /survey_marco/check API 로 등록 전 중복/유사 작업 조회 (로그인 필요)"""
    return render_template('marco/survey_find.html')
