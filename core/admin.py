from django.contrib import admin
from django.contrib.auth.models import Group
from django.core.mail import send_mail
from django.conf import settings
from .models import (
    Users, Resources, ResourceCategories, Requests, 
    Deliveries, RequestItems, DeliveryItems, Feedback
)

# --- 1. БЕЗПЕЧНЕ ПРИХОВУВАННЯ СТАНДАРТНИХ ГРУП ---
# Універсальний метод: перевіряємо, чи зареєстрована модель, перш ніж видаляти
if admin.site.is_registered(Group):
    admin.site.unregister(Group)

# --- 2. НАЛАШТУВАННЯ ЗАГОЛОВКІВ АДМІН-ПАНЕЛІ ---
admin.site.site_header = "Help Coordination Center"
admin.site.site_title = "Панель управління"
admin.site.index_title = "Адміністрування системи"


# --- 3. РЕЄСТРАЦІЯ ОСНОВНИХ МОДЕЛЕЙ ---
@admin.register(Users)
class UsersAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'email', 'role', 'is_active', 'created_at')
    list_filter = ('role', 'is_active')
    search_fields = ('full_name', 'email')

@admin.register(ResourceCategories)
class ResourceCategoriesAdmin(admin.ModelAdmin):
    list_display = ('name',)

@admin.register(Resources)
class ResourcesAdmin(admin.ModelAdmin):
    list_display = ('name', 'quantity_on_hand', 'unit', 'category')
    list_filter = ('category',)
    search_fields = ('name',)

@admin.register(Requests)
class RequestsAdmin(admin.ModelAdmin):
    list_display = ('request_id', 'created_by_user', 'status', 'created_at')
    list_filter = ('status',)
    raw_id_fields = ('created_by_user', 'handled_by_user')

@admin.register(Deliveries)
class DeliveriesAdmin(admin.ModelAdmin):
    list_display = ('delivery_id', 'request', 'status', 'dispatched_by_user')
    list_filter = ('status',)

# Реєструємо деталі для зручності (щоб їх можна було редагувати окремо)
admin.site.register(RequestItems)
admin.site.register(DeliveryItems)


# --- 4. РЕЄСТРАЦІЯ ЗВОРОТНОГО ЗВ'ЯЗКУ ТА ВІДПРАВКА EMAIL ---
@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ('name', 'email', 'subject', 'is_processed', 'created_at')
    list_filter = ('is_processed', 'created_at')
    
    # Поля, які адмін не може змінювати (тільки читати)
    readonly_fields = ('name', 'email', 'subject', 'message', 'created_at')
    
    # Порядок відображення полів у самій формі
    fields = ('name', 'email', 'subject', 'message', 'admin_reply', 'is_processed', 'created_at')
    
    # Метод спрацьовує при збереженні об'єкта в адмінці
    def save_model(self, request, obj, form, change):
        # Якщо адмін написав відповідь і статус ще не "Опрацьовано"
        if obj.admin_reply and not obj.is_processed:
            subject = f"Відповідь на ваше звернення: {obj.subject}"
            message = (
                f"Вітаємо, {obj.name}!\n\n"
                f"Адміністратор Help Coordination Center відповів на ваше запитання:\n"
                f"------------------------------------------\n"
                f"{obj.admin_reply}\n"
                f"------------------------------------------\n\n"
                f"Дякуємо, що ви з нами!"
            )
            
            try:
                # ВІДПРАВКА EMAIL
                send_mail(
                    subject,
                    message,
                    settings.DEFAULT_FROM_EMAIL,
                    [obj.email], # Відправляємо на пошту, вказану користувачем
                    fail_silently=False,
                )
                # Позначаємо як опрацьоване тільки після успішної відправки
                obj.is_processed = True
            except Exception as e:
                # Якщо немає інтернету або помилка SMTP — виводимо повідомлення адміну
                from django.contrib import messages
                messages.error(request, f"Помилка відправки Email: {e}")
      
        super().save_model(request, obj, form, change)

    def log_addition(self, request, object, message):
        """Вимикаємо логування створення, щоб уникнути помилки FK"""
        pass

    def log_change(self, request, object, message):
        """Вимикаємо логування редагування"""
        pass

    def log_deletion(self, request, object, object_repr):
        """Вимикаємо логування видалення"""
        pass