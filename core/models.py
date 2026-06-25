from django.db import models
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin

# --- Менеджер користувачів ---
class UsersManager(BaseUserManager):
    def create_user(self, email, full_name, password=None, **extra_fields):
        if not email:
            raise ValueError('Email обов’язковий')
        email = self.normalize_email(email)
        user = self.model(email=email, full_name=full_name, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, full_name, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', 'admin')
        return self.create_user(email, full_name, password, **extra_fields)

# --- Модель Користувача (Вимога №1) ---
class Users(AbstractBaseUser, PermissionsMixin):
    user_id = models.AutoField(primary_key=True, verbose_name="ID")
    full_name = models.CharField(max_length=255, verbose_name="ПІБ")
    email = models.EmailField(unique=True, verbose_name="Email (Логін)")
    #password_hash = models.CharField(max_length=255, verbose_name="Хеш пароля") 
    phone_number = models.CharField(max_length=15, blank=True, null=True, verbose_name="Номер телефону")
    role = models.CharField(max_length=20, choices=[
        ('applicant', 'Заявник'),
        ('operator', 'Оператор'),
        ('coordinator', 'Координатор'),
        ('storekeeper', 'Комірник'),
        ('admin', 'Адмін'),
    ], verbose_name="Роль")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Дата створення")
    is_active = models.BooleanField(default=True, verbose_name="Активний")
    is_staff = models.BooleanField(default=False, verbose_name="Доступ до адмінки")

    groups = models.ManyToManyField(
        'auth.Group',
        related_name='custom_user_set',
        blank=True,
        help_text='Групи, до яких належить користувач.',
        verbose_name='Групи',
    )
    user_permissions = models.ManyToManyField(
        'auth.Permission',
        related_name='custom_user_permissions_set',
        blank=True,
        help_text='Специфічні права для цього користувача.',
        verbose_name='Права користувача',
    )

    objects = UsersManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['full_name']

    class Meta:
        db_table = 'users'
        verbose_name = 'Користувач'
        verbose_name_plural = '1. Користувачі'

    def __str__(self):
        return f"{self.full_name} ({self.get_role_display()})"

# --- Складський облік (Вимога №3) ---
class ResourceCategories(models.Model):
    category_id = models.AutoField(primary_key=True, verbose_name="ID")
    name = models.CharField(max_length=100, verbose_name="Назва категорії")
    description = models.TextField(blank=True, null=True, verbose_name="Опис")

    class Meta:
        db_table = 'resource_categories'
        verbose_name = 'Категорія товарів'
        verbose_name_plural = "2. Категорії товарів"

    def __str__(self):
        return self.name

class Resources(models.Model):
    resource_id = models.AutoField(primary_key=True, verbose_name="ID")
    category = models.ForeignKey(ResourceCategories, on_delete=models.SET_NULL, null=True, verbose_name="Категорія")
    name = models.CharField(max_length=255, verbose_name="Назва товару")
    unit = models.CharField(max_length=50, verbose_name="Одиниці виміру")
    quantity_on_hand = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, verbose_name="Залишок")

    class Meta:
        db_table = 'resources'
        verbose_name = 'Товар (Ресурс)'
        verbose_name_plural = "3. Номенклатура (Склад)"

    def __str__(self):
        return f"{self.name} ({self.quantity_on_hand} {self.unit})"

# --- Управління Запитами (Вимога №2 та №4) ---
class Requests(models.Model):
    request_id = models.AutoField(primary_key=True, verbose_name="ID")
    created_by_user = models.ForeignKey(Users, on_delete=models.CASCADE, related_name='requests_created', verbose_name="Заявник")
    handled_by_user = models.ForeignKey(Users, on_delete=models.SET_NULL, null=True, blank=True, related_name='requests_handled', verbose_name="Обробляє (Оператор/Координатор)")
    description = models.TextField(verbose_name="Опис потреби")
    status = models.CharField(max_length=20, choices=[
        ('new', 'Новий'),
        ('pending', 'В обробці'),
        ('approved', 'Підтверджено'),
        ('dispatched', 'Відправлено'),
        ('completed', 'Виконано'),
        ('rejected', 'Відхилено'),
    ], default='new', verbose_name="Статус")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Створено")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Оновлено")

    class Meta:
        db_table = 'requests'
        verbose_name = 'Запит на допомогу'
        verbose_name_plural = "4. Запити на допомогу"
        
    def __str__(self):
        return f"Запит #{self.request_id} від {self.created_by_user.full_name}"

class RequestItems(models.Model):
    request_item_id = models.AutoField(primary_key=True, verbose_name="ID")
    request = models.ForeignKey(Requests, on_delete=models.CASCADE, related_name='items', verbose_name="Запит")
    resource = models.ForeignKey(Resources, on_delete=models.CASCADE, verbose_name="Товар")
    quantity_requested = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Кількість")

    class Meta:
        db_table = 'request_items'
        verbose_name = 'Товар у запиті'
        verbose_name_plural = "Деталі: Товари у запитах"

# --- Доставка та Ланцюг Відстеження (Вимога №5) ---
class Deliveries(models.Model):
    delivery_id = models.AutoField(primary_key=True, verbose_name="ID")
    request = models.ForeignKey(Requests, on_delete=models.CASCADE, verbose_name="Запит")
    dispatched_by_user = models.ForeignKey(Users, on_delete=models.CASCADE, verbose_name="Видав")
    status = models.CharField(max_length=20, choices=[
        ('preparing', 'Підготовка'),
        ('in_transit', 'В дорозі'),
        ('delivered', 'Доставлено'),
        ('failed', 'Помилка'),
    ], default='preparing', verbose_name="Статус")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Дата створення")

    class Meta:
        db_table = 'deliveries'
        verbose_name = 'Накладна'
        verbose_name_plural = "5. Накладні (Журнал видачі)"
        
    def __str__(self):
        return f"Накладна #{self.delivery_id} до Запиту #{self.request.request_id}"

class DeliveryItems(models.Model):
    delivery_item_id = models.AutoField(primary_key=True, verbose_name="ID")
    delivery = models.ForeignKey(Deliveries, on_delete=models.CASCADE, related_name='items', verbose_name="Накладна")
    resource = models.ForeignKey(Resources, on_delete=models.CASCADE, verbose_name="Товар")
    quantity_dispatched = models.DecimalField(max_digits=10, decimal_places=2, verbose_name="Видана кількість")

    class Meta:
        db_table = 'delivery_items'
        verbose_name = 'Виданий товар'
        verbose_name_plural = "Деталі: Видані товари"

class Feedback(models.Model):
    name = models.CharField(max_length=255, verbose_name="Ім'я відправника")
    email = models.EmailField(verbose_name="Email для відповіді")
    subject = models.CharField(max_length=255, verbose_name="Тема звернення")
    message = models.TextField(verbose_name="Текст повідомлення")
    
    # Поля для адміністратора
    admin_reply = models.TextField(blank=True, null=True, verbose_name="Ваша відповідь")
    is_processed = models.BooleanField(default=False, verbose_name="Опрацьовано")
    
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Дата отримання")

    class Meta:
        verbose_name = "Зворотний зв'язок"
        verbose_name_plural = "6. Зворотний зв'язок (Повідомлення)"

    def __str__(self):
        return f"Повідомлення від {self.name} - {self.subject}"