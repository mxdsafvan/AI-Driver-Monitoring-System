from django.db import models
from django.contrib.auth.models import AbstractUser, BaseUserManager

# Create your models here.

class CustomUserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("The Email field must be set")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(email, password, **extra_fields)


# Custom user model
class User(AbstractUser):

    email = models.EmailField(unique=True)  
    phone = models.CharField(max_length=15, null=True, blank=True)
    fullname = models.CharField(max_length=100, null=True, blank=True)
    username = None

    objects = CustomUserManager()

    class Meta:
        db_table = 'user'

    def __str__(self):
        return self.fullname

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []


class Drivers(models.Model):
    driver_name = models.CharField(max_length=50)
    contact_info = models.CharField(max_length=50 )
    email = models.EmailField(unique=True,blank=True,null=True)
    password = models.CharField(max_length=250,blank=True,null=True )
    license_info = models.CharField(max_length=50 )
    license_image = models.ImageField(upload_to='license_images/', null=True, blank=True)
    is_authorized = models.BooleanField(default=False)
    date_added = models.DateField(auto_now_add=True)
    rating = models.IntegerField(default=100)

    def __str__(self):
        return self.driver_name


class Incidents(models.Model):
    driver = models.ForeignKey(Drivers, on_delete=models.CASCADE, null=True)
    incident_type = models.CharField(max_length=50) # e.g., 'drowsy', 'phone', 'emotion_angry'
    image = models.ImageField(upload_to='captures/', null=True)
    timestamp = models.DateTimeField(auto_now_add=True)
    severity = models.CharField(max_length=20, default='Medium') # Low, Medium, High

    def __str__(self):
        return f"{self.driver.driver_name} - {self.incident_type} - {self.timestamp}"    

class Message(models.Model):
    driver = models.ForeignKey(Drivers, on_delete=models.CASCADE)
    sender = models.CharField(max_length=10) # 'driver' or 'admin'
    content = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.sender} -> {self.driver.driver_name}: {self.content[:20]}"







