from flask import Blueprint, render_template

bp = Blueprint('main', __name__)

@bp.route('/')
def index():
    """Serves the primary marketing & dynamic welcome home panel."""
    return render_template('index.html')

@bp.route('/pricing')
def pricing():
    """Serves our premium SLA license pricing tier information grids."""
    return render_template('pricing.html')