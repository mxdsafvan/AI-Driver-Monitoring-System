from django.shortcuts import render,redirect
from django.contrib.auth.hashers import make_password
from .models import*
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.db.models import Avg
from django.views.decorators.cache import cache_control
from django.db.models import Count
from django.db.models.functions import TruncDate
import json
from django.utils import timezone
import datetime


from django.contrib.auth.hashers import check_password

def home(request):
    if request.user.is_authenticated:
        return redirect('admin_dashboard' if request.user.is_superuser else 'user_dashboard')
    if request.session.get('is_driver'):
        return redirect('driver_dashboard')
    return render(request,'newhome.html')

def about(request):
    if request.user.is_authenticated:
        return redirect('admin_dashboard' if request.user.is_superuser else 'user_dashboard')
    if request.session.get('is_driver'):
        return redirect('driver_dashboard')
    return render(request,'login.html')



def registration(request):
    if request.method == "POST":
        fullname = request.POST.get('full_name')
        phone = request.POST.get('phone_no')
        license = request.POST.get('license_no')
        email = request.POST.get('email')
        password = request.POST.get('password')
        license_image = request.FILES.get('license_image')

        if not (phone and phone.isdigit() and len(phone) == 10):
            messages.error(request, "Phone number must be exactly 10 digits.")
            return render(request, 'register.html')
            
        import re
        license_pattern = r'^[A-Z]{2}[-\s]?[0-9]{2}[-\s]?(19|20)[0-9]{2}[-\s]?[0-9]{6,7}$'
        if not re.match(license_pattern, license):
            messages.error(request, "Invalid Driver's License format.")
            return render(request, 'register.html')

        result = Drivers.objects.create(driver_name=fullname, contact_info=phone , license_info=license, email=email , password=make_password(password), license_image=license_image)
        result.save()
        messages.success(request, "Registration successful! Please login.")
        return redirect('/#auth')
    return render(request, 'register.html')


# Create your views here.
# Create your views here.
def signin(request):
    if request.method == "POST":
        email = request.POST.get('email')
        password = request.POST.get('password')

        # Try to authenticate as a Standard User/Admin
        # Note: Since USERNAME_FIELD is 'email', passed as kwarg should work.
        user = authenticate(request, email=email, password=password)

        if user is not None:
            login(request, user)
            
            # If user is superuser/admin (optional check)
            if user.is_superuser:
                # Redirect to user dashboard or admin
                return redirect('admin_dashboard')
            else:
                 # Standard user
                return redirect('user_dashboard')

        else:
            # Check if it is a Driver
            try:
                driver = Drivers.objects.get(email=email)
                if check_password(password, driver.password):
                    # Manual session handling for Driver
                    request.session['driver_id'] = driver.id
                    request.session['driver_email'] = driver.email
                    request.session['is_driver'] = True
                    return redirect('driver_dashboard')
                else:
                    messages.error(request, "Invalid email or password.")
                    return redirect('/#auth')
            except Drivers.DoesNotExist:
                messages.error(request, "Invalid email or password.")
                return redirect('/#auth')

    return redirect('/#auth')

@cache_control(no_cache=True, must_revalidate=True, no_store=True)
def custom_logout(request):
    logout(request)
    request.session.flush()
    return redirect('home')

@cache_control(no_cache=True, must_revalidate=True, no_store=True)
def user_dashboard(request):
    if not request.user.is_authenticated:
        return redirect('login')
    return render(request, 'user_dashboard.html')

@cache_control(no_cache=True, must_revalidate=True, no_store=True)
def driver_dashboard(request):
    if not request.session.get('is_driver'):
        return redirect('login')
    
    driver_id = request.session.get('driver_id')
    try:
        driver = Drivers.objects.get(id=driver_id)
    except Drivers.DoesNotExist:
        messages.error(request, "Driver not found.")
        return redirect('login')

    # Fetch incidents for this driver
    incidents = Incidents.objects.filter(driver=driver).order_by('-timestamp')[:5] 
    
    # Calculate mock safety score based on rating (simple mapping for now)
    safety_score = driver.rating
    
    analytics = {
        "harsh_braking": 0, # Placeholder
        "speeding_events": 0, # Placeholder
        "hours_driven": 0, # Placeholder
        "rating": driver.rating
    }
    
    # Mock alerts/tips can remain or be dynamic later
    alerts = []
    if safety_score < 70:
        alerts.append({"type": "warning", "message": "Your safety rating is low. Please drive carefully."})
    
    safety_tips = [
        "Maintain a safe following distance of 3 seconds.",
        "Check your mirrors every 5-8 seconds.",
    ]

    unread_count = Message.objects.filter(driver=driver, sender='admin', is_read=False).count()
    unauthorized_incidents = Incidents.objects.filter(incident_type="unknown").order_by('-timestamp')[:5]

    context = {
        'driver': driver,
        'incidents': incidents,
        'unauthorized_incidents': unauthorized_incidents,
        'safety_score': safety_score,
        'alerts': alerts,
        'safety_tips': safety_tips,
        'analytics': analytics,
        'chat_messages': Message.objects.filter(driver=driver).order_by('timestamp'),
        'unread_count': unread_count,
    }

    return render(request, 'driver_dashboard.html', context)

@cache_control(no_cache=True, must_revalidate=True, no_store=True)
def admin_dashboard(request):
    if not request.user.is_superuser:
        return redirect('home')
    
    drivers = Drivers.objects.all()
    for driver in drivers:
        driver.unread_count = Message.objects.filter(driver=driver, sender='driver', is_read=False).count()
        
    incidents = Incidents.objects.all().order_by('-timestamp')[:20] # recent 20
    
    avg_rating = drivers.aggregate(Avg('rating'))['rating__avg']
    if avg_rating:
        avg_rating = round(avg_rating)
    else:
        avg_rating = 87
    
    # Chart Data Preparation
    # 1. Incidents by Type
    incident_types = Incidents.objects.values('incident_type').annotate(count=Count('id'))
    labels_type = [item['incident_type'].replace('_', ' ').title() for item in incident_types]
    data_type = [item['count'] for item in incident_types]
    
    # 2. Incidents Trend (Last 7 Days)
    seven_days_ago = timezone.now() - datetime.timedelta(days=7)
    incidents_by_date = Incidents.objects.filter(timestamp__gte=seven_days_ago)\
        .annotate(date=TruncDate('timestamp'))\
        .values('date').annotate(count=Count('id')).order_by('date')
    
    date_labels = []
    date_data = []
    for i in range(6, -1, -1):
        day = (timezone.now() - datetime.timedelta(days=i)).date()
        date_labels.append(day.strftime('%b %d'))
        count = next((item['count'] for item in incidents_by_date if item['date'] == day), 0)
        date_data.append(count)
    
    context = {
        'drivers': drivers,
        'incidents': incidents,
        'avg_rating': avg_rating,
        'chart_labels_type': json.dumps(labels_type),
        'chart_data_type': json.dumps(data_type),
        'chart_labels_date': json.dumps(date_labels),
        'chart_data_date': json.dumps(date_data),
    }
    return render(request, 'admin_dashboard.html', context)
@cache_control(no_cache=True, must_revalidate=True, no_store=True)
def admin_chat(request, driver_id):
    if not request.user.is_superuser:
        return redirect('home')
    
    driver = Drivers.objects.get(id=driver_id)
    messages_list = Message.objects.filter(driver=driver).order_by('timestamp')
    
    if request.method == 'POST':
        content = request.POST.get('content')
        if content:
            Message.objects.create(driver=driver, sender='admin', content=content)
            return redirect('admin_chat', driver_id=driver.id)

    context = {
        'driver': driver,
        'chat_messages': messages_list
    }
    return render(request, 'admin_chat.html', context)

@cache_control(no_cache=True, must_revalidate=True, no_store=True)
def driver_chat(request):
    if not request.session.get('is_driver'):
         return redirect('login')
    
    driver_id = request.session.get('driver_id')
    driver = Drivers.objects.get(id=driver_id)

    # Mark unread messages from admin as read
    Message.objects.filter(driver=driver, sender='admin', is_read=False).update(is_read=True)

    messages_list = Message.objects.filter(driver=driver).order_by('timestamp')

    if request.method == 'POST':
        content = request.POST.get('content')
        if content:
            Message.objects.create(driver=driver, sender='driver', content=content)
            return redirect('driver_chat')

    context = {
        'driver': driver,
        'chat_messages': messages_list
    }
    return render(request, 'driver_chat.html', context)


@cache_control(no_cache=True, must_revalidate=True, no_store=True)
def driver_profile(request):
    if not request.session.get('is_driver'):
         return redirect('login')
    
    driver_id = request.session.get('driver_id')
    driver = Drivers.objects.get(id=driver_id)
    unread_count = Message.objects.filter(driver=driver, sender='admin', is_read=False).count()

    context = {
        'driver': driver,
        'unread_count': unread_count
    }
    return render(request, 'driver_profile.html', context)


@cache_control(no_cache=True, must_revalidate=True, no_store=True)
def manage_drivers(request):
    if not request.user.is_superuser:
        return redirect('home')

    if request.method == "POST":
        driver_id = request.POST.get('driver_id')
        action = request.POST.get('action')
        
        try:
            driver = Drivers.objects.get(id=driver_id)
            if action == "authorize":
                driver.is_authorized = True
                messages.success(request, f"{driver.driver_name} has been authorized.")
                driver.save()
            elif action == "revoke":
                driver.is_authorized = False
                messages.warning(request, f"Access revoked for {driver.driver_name}.")
                driver.save()
            elif action == "delete":
                driver.delete()
                messages.success(request, f"Driver {driver.driver_name} has been deleted.")
                return redirect('manage_drivers')
        except Drivers.DoesNotExist:
            messages.error(request, "Driver not found.")
        
        return redirect('manage_drivers')

    drivers = Drivers.objects.all().order_by('-date_added')
    return render(request, 'manage_drivers.html', {'drivers': drivers})


@cache_control(no_cache=True, must_revalidate=True, no_store=True)
def all_incidents(request):
    if not request.user.is_superuser:
        return redirect('home')
    
    incidents = Incidents.objects.all().order_by('-timestamp')
    return render(request, 'all_incidents.html', {'incidents': incidents})

def delete_incident(request, incident_id):
    if not request.user.is_superuser:
        return redirect('home')
        
    if request.method == "POST":
        try:
            incident = Incidents.objects.get(id=incident_id)
            incident.delete()
            messages.success(request, "Incident and image deleted successfully.")
        except Incidents.DoesNotExist:
            messages.error(request, "Incident not found.")
            
    referer = request.META.get('HTTP_REFERER')
    if referer:
        return redirect(referer)
    return redirect('admin_dashboard')


