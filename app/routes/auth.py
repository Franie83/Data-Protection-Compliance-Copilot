from flask import Blueprint, render_template, redirect, url_for, flash, request, current_app
from flask_login import login_user, logout_user, login_required, current_user
from app import db
from app.models import User

bp = Blueprint('auth', __name__, url_prefix='/auth')

@bp.route('/register', methods=['GET', 'POST'])
def register():
    """Sign up new compliance officers and automatically provision primary schemas."""
    if current_user.is_authenticated:
        return redirect(url_for('upload.index'))
        
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        full_name = request.form.get('full_name', '').strip()
        organization_name = request.form.get('organization_name', '').strip()
        access_code = request.form.get('access_code', '').strip() # Code to obtain admin privilege

        # Validate inputs
        if not email or not password or not full_name:
            flash("Please fill in all required registration fields.", "danger")
            return render_template('auth/register.html')

        # Check existing user
        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            flash("An account is already registered with this email address.", "danger")
            return render_template('auth/register.html')

        # Auto-detect role. If code matches 'EDOSECURITY2026', register as Admin
        role = 'user'
        if access_code == 'EDOSECURITY2026':
            role = 'admin'

        try:
            new_user = User(
                email=email,
                full_name=full_name,
                organization_name=organization_name,
                role=role
            )
            new_user.set_password(password)
            
            db.session.add(new_user)
            db.session.commit()
            
            # If they registered an admin user, let them know!
            if role == 'admin':
                flash("Administrator account established successfully! Please log in.", "success")
            else:
                flash("Your account has been registered. Welcome! Please sign in.", "success")
                
            return redirect(url_for('auth.login'))
        except Exception as e:
            db.session.rollback()
            flash(f"Database error during registration: {str(e)}", "danger")
            
    return render_template('auth/register.html')


@bp.route('/login', methods=['GET', 'POST'])
def login():
    """Exchanges and validates sign-in credentials, establishing session markers."""
    if current_user.is_authenticated:
        return redirect(url_for('upload.index'))
        
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        remember = True if request.form.get('remember_me') else False
        
        if not email or not password:
            flash("Email and password fields are required.", "danger")
            return render_template('auth/login.html')

        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            flash("Invalid email or password. Please verify credentials.", "danger")
            return render_template('auth/login.html')

        if not user.is_active:
            flash("This account has been deactivated. Contact the platform administrator for assistance.", "warning")
            return render_template('auth/login.html')

        # Log user in
        login_user(user, remember=remember)
        
        # Pull return-to parameters if interactive redirect occurs
        next_page = request.args.get('next')
        if not next_page or not next_page.startswith('/'):
            if user.is_admin:
                next_page = url_for('admin.regulations')
            else:
                next_page = url_for('upload.index')
                
        flash(f"Assigned Compliance Session initialized. Welcome back, {user.full_name}!", "success")
        return redirect(next_page)
        
    return render_template('auth/login.html')


@bp.route('/logout')
@login_required
def logout():
    """Disconnects the authenticated session, cleaning local cookie markers."""
    logout_user()
    flash("You have been signed out of Edo Compliance Copilot.", "info")
    return redirect(url_for('main.index'))


# ======================= QUICK SIGN-IN (DEVELOPMENT ONLY) =======================

@bp.route('/quick-login', methods=['POST'])
def quick_login():
    """
    DEVELOPMENT ONLY: Instantly sign in as Admin or End User.
    These buttons should be hidden or removed in production.
    """
    # Safety: only allow when Flask is in debug mode
    if not current_app.debug:
        flash("Quick login is only available in development environment.", "danger")
        return redirect(url_for('auth.login'))
    
    role = request.form.get('role')
    if role not in ['admin', 'user']:
        flash("Invalid role specified.", "danger")
        return redirect(url_for('auth.login'))
    
    # Map role to demo credentials
    email = f"{role}@example.com"
    full_name = f"{role.capitalize()} User"
    
    user = User.query.filter_by(email=email).first()
    if user and not user.is_active:
        flash("This demo account has been deactivated.", "danger")
        return redirect(url_for('auth.login'))

    if not user:
        # Create a demo user for this role
        user = User(
            email=email,
            full_name=full_name,
            organization_name="Demo Organization",
            role=role
        )
        user.set_password("demo123")   # any dummy password, not used for quick login
        db.session.add(user)
        db.session.commit()
        flash(f"Created new {role} demo account.", "info")
    
    login_user(user)
    flash(f"Signed in as {user.full_name} ({role}) – Demo Mode.", "success")
    
    # Redirect based on role
    if user.is_admin:
        return redirect(url_for('admin.regulations'))
    else:
        return redirect(url_for('upload.index'))