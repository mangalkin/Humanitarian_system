from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.db import transaction
from django.contrib.auth import login, authenticate, logout
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.decorators import login_required
import csv
from django.http import HttpResponse
from .models import Requests, Resources, Deliveries, DeliveryItems, RequestItems, Users, Feedback
from decimal import Decimal
from django.db.models import Q, Count, Sum
from django.core.mail import send_mail
from django.conf import settings

# --- ГОЛОВНА СТОРІНКА (ЛЕНДІНГ) З ФОРМОЮ ТА СТАТИСТИКОЮ ---
def home_page(request):
    if request.method == 'POST' and 'feedback_form' in request.POST:
        name = request.POST.get('name')
        email = request.POST.get('email')
        subject = request.POST.get('subject')
        message = request.POST.get('message')
        
        if name and email and subject and message:
            Feedback.objects.create(
                name=name,
                email=email,
                subject=subject,
                message=message
            )
            messages.success(request, "Дякуємо! Ваше повідомлення надіслано. Адміністратор відповість вам на пошту.")
            return redirect('home') 

    # --- ПІДРАХУНОК СТАТИСТИКИ ДЛЯ ДАШБОРДУ ---
    total_requests = Requests.objects.count()
    completed_requests = Requests.objects.filter(status__in=['dispatched', 'completed']).count()
    # Підраховуємо суму всіх виданих товарів (якщо база порожня, повертаємо 0)
    total_delivered = DeliveryItems.objects.aggregate(total=Sum('quantity_dispatched'))['total'] or 0

    context = {
        'total_requests': total_requests,
        'completed_requests': completed_requests,
        'total_delivered': int(total_delivered) # Конвертуємо у ціле число для красивого відображення
    }
            
    return render(request, 'core/index.html', context)

# --- СИСТЕМА АВТОРИЗАЦІЇ ---
def custom_login(request):
    if request.user.is_authenticated:
        return redirect_by_role(request.user)

    if request.method == 'POST':
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            username = form.cleaned_data.get('username')
            password = form.cleaned_data.get('password')
            user = authenticate(username=username, password=password)
            if user is not None:
                login(request, user)
                messages.success(request, f"Вітаємо, {user.full_name}!")
                return redirect_by_role(user)
        else:
            messages.error(request, "Неправильний email або пароль.")
    else:
        form = AuthenticationForm()
    
    return render(request, 'core/login.html', {'form': form})

def custom_logout(request):
    logout(request)
    messages.info(request, "Ви успішно вийшли із системи.")
    return redirect('login')

# Функція для маршрутизації за ролями
def redirect_by_role(user):
    if user.role in ['coordinator', 'operator', 'admin']:
        return redirect('dashboard')
    elif user.role == 'applicant':
        return redirect('applicant_dashboard') 
    elif user.role == 'storekeeper':
        return redirect('warehouse_dashboard')
    return redirect('login')


# --- ЗАХИЩЕНІ СТОРІНКИ КООРДИНАТОРА ---
@login_required(login_url='login')
def coordinator_dashboard(request):
    # 1. Беремо всі запити
    requests_qs = Requests.objects.all()

    # 2. Зчитуємо дані, які прийшли з нашої форми пошуку на сторінці
    search_query = request.GET.get('search', '')
    status_filter = request.GET.get('status', '')
    sort_by = request.GET.get('sort', '-created_at')

    # 3. Якщо введено текст у пошук — шукаємо по ID або ПІБ Заявника
    if search_query:
        requests_qs = requests_qs.filter(
            Q(request_id__icontains=search_query) | 
            Q(created_by_user__full_name__icontains=search_query)
        )

    # 4. Якщо обрано конкретний статус — фільтруємо за ним
    if status_filter:
        requests_qs = requests_qs.filter(status=status_filter)

    # 5. Застосовуємо обране сортування
    if sort_by == 'applicant_name':
        requests_qs = requests_qs.order_by('created_by_user__full_name')
    elif sort_by in ['created_at', '-created_at']:
        requests_qs = requests_qs.order_by(sort_by)
    else:
        # Сортування за замовчуванням (найновіші зверху)
        requests_qs = requests_qs.order_by('-created_at')

    # 6. Відправляємо відфільтровані дані в шаблон
    return render(request, 'core/dashboard.html', {'requests': requests_qs})

@login_required(login_url='login')
def request_detail(request, request_id):
    req = get_object_or_404(Requests, pk=request_id)
    available_resources = Resources.objects.filter(quantity_on_hand__gt=0)
    
    # Обробка форми видачі товару
    if request.method == 'POST':
        resource_id = request.POST.get('resource_id')
        quantity_str = request.POST.get('quantity')

        if resource_id and quantity_str:
            try:
                quantity = Decimal(quantity_str)
                resource = get_object_or_404(Resources, pk=resource_id)

                if quantity > 0:
                    if quantity <= resource.quantity_on_hand:
                        with transaction.atomic():
                            # 1. Створюємо або знаходимо накладну (Delivery)
                            delivery, created = Deliveries.objects.get_or_create(
                                request=req,
                                status='preparing',
                                defaults={'dispatched_by_user': request.user}
                            )
                            
                            # 2. Додаємо товар у накладну (DeliveryItems)
                            DeliveryItems.objects.create(
                                delivery=delivery,
                                resource=resource,
                                quantity_dispatched=quantity
                            )
                            
                            # 3. Віднімаємо зі складу
                            resource.quantity_on_hand -= quantity
                            resource.save()
                            
                            # 4. Оновлюємо статус запиту на "В обробці" або "Відправлено"
                            if req.status == 'new':
                                req.status = 'pending'
                                req.save()

                                # --- БЛОК ВІДПРАВКИ EMAIL ---
                                subject = f'Оновлення статусу вашого запиту #{req.request_id}'
                                message = (
                                    f"Вітаємо, {req.created_by_user.full_name}!\n\n"
                                    f"Ваш запит на допомогу (ID: {req.request_id}) взято в роботу.\n"
                                    f"Поточний статус: В обробці.\n\n"
                                    f"Координатор {request.user.full_name} щойно додав перші позиції до вашої накладної.\n"
                                    f"Ми повідомимо вас, коли допомога буде готова до відправки.\n\n"
                                    f"З повагою,\nКоманда Help Coordination Center"
                                )
                                
                                recipient_list = ['dmytrii.halkin@gmail.com']
                                # recipient_list = [req.created_by_user.email]
                                
                                try:
                                    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, recipient_list, fail_silently=False)
                                    messages.success(request, f'✉️ Email-повідомлення успішно відправлено на {recipient_list[0]}')
                                except Exception as e:
                                    messages.warning(request, f'Товар видано, але сталася помилка відправки Email: {e}')

                        messages.success(request, f'✅ Успішно видано: {quantity} {resource.unit} ("{resource.name}").')
                    else:
                        messages.error(request, f'Помилка: На складі недостатньо товару. Доступно: {resource.quantity_on_hand} {resource.unit}.')
                else:
                    messages.error(request, 'Помилка: Кількість має бути більшою за нуль.')
            except ValueError:
                messages.error(request, 'Помилка: Введіть коректне число.')
            except Exception as e:
                messages.error(request, f'Сталася помилка при видачі: {e}')
                
        return redirect('request_detail', request_id=req.request_id)

    return render(request, 'core/request_detail.html', {
        'req': req,
        'available_resources': available_resources
    })

@login_required(login_url='login')
def applicant_dashboard(request):
    if request.user.role != 'applicant':
        messages.error(request, "У вас немає доступу до кабінету заявника.")
        return redirect('dashboard')

    if request.method == 'POST':
        description = request.POST.get('description')
        resource_ids = request.POST.getlist('resource_id[]')
        quantities = request.POST.getlist('quantity[]')
        
        if description:
            with transaction.atomic():
                new_request = Requests.objects.create(
                    created_by_user=request.user,
                    description=description,
                    status='new'
                )
                
                for res_id, qty in zip(resource_ids, quantities):
                    if res_id and qty:
                        try:
                            quantity = float(qty)
                            if quantity > 0:
                                resource = Resources.objects.get(pk=res_id)
                                RequestItems.objects.create(
                                    request=new_request,
                                    resource=resource,
                                    quantity_requested=quantity
                                )
                        except (ValueError, Resources.DoesNotExist):
                            continue 
                            
            messages.success(request, 'Ваш запит успішно відправлено Координаторам!')
            return redirect('applicant_dashboard')
        else:
            messages.error(request, 'Будь ласка, опишіть вашу потребу.')

    my_requests = Requests.objects.filter(created_by_user=request.user).order_by('-created_at')
    available_resources = Resources.objects.all().order_by('name')
    
    return render(request, 'core/applicant_dashboard.html', {
        'requests': my_requests,
        'resources': available_resources
    })

@login_required(login_url='login')
def applicant_request_detail(request, request_id):
    if request.user.role != 'applicant':
        return redirect('dashboard')
        
    req = get_object_or_404(Requests, pk=request_id, created_by_user=request.user)
    
    if request.method == 'POST' and 'confirm_receipt' in request.POST:
        if req.status == 'dispatched':
            req.status = 'completed'
            req.save()
            messages.success(request, 'Дякуємо! Ви успішно підтвердили отримання допомоги. Запит закрито.')
        return redirect('applicant_request_detail', request_id=req.request_id)

    return render(request, 'core/applicant_request_detail.html', {'req': req})

@login_required(login_url='login')
def warehouse_dashboard(request):
    if request.user.role not in ['storekeeper', 'coordinator', 'admin']:
        messages.error(request, "У вас немає доступу до управління складом.")
        return redirect('dashboard')

    if request.method == 'POST':
        resource_id = request.POST.get('resource_id')
        added_quantity_str = request.POST.get('added_quantity')

        if resource_id and added_quantity_str:
            try:
                added_quantity = Decimal(added_quantity_str)
                MAX_LIMIT = Decimal('99999999.99') 

                if added_quantity > 0:
                    resource = get_object_or_404(Resources, pk=resource_id)
                    new_total = resource.quantity_on_hand + added_quantity
                    
                    if new_total <= MAX_LIMIT:
                        with transaction.atomic():
                            resource.quantity_on_hand = new_total
                            resource.save()
                        messages.success(request, f'✅ Успішно оприбутковано: {added_quantity} {resource.unit} ("{resource.name}").')
                    else:
                        messages.error(request, f'Помилка: Перевищено максимальну місткість складу. Доступно для поповнення: {MAX_LIMIT - resource.quantity_on_hand} {resource.unit}.')
                else:
                    messages.error(request, 'Помилка: Кількість має бути більшою за нуль.')
            except ValueError:
                messages.error(request, 'Помилка: Введіть коректне число.')
            except Exception as e:
                messages.error(request, 'Помилка обробки числа. Перевірте введені дані.')
        
        return redirect('warehouse_dashboard')

    search_query = request.GET.get('q', '')
    sort_by = request.GET.get('sort', 'name_asc')

    resources = Resources.objects.select_related('category')

    if search_query:
        resources = resources.filter(
            Q(name__icontains=search_query) | 
            Q(category__name__icontains=search_query)
        )

    if sort_by == 'name_asc':
        resources = resources.order_by('name')
    elif sort_by == 'name_desc':
        resources = resources.order_by('-name')
    elif sort_by == 'qty_desc':
        resources = resources.order_by('-quantity_on_hand')
    elif sort_by == 'qty_asc':
        resources = resources.order_by('quantity_on_hand') 
    else:
        resources = resources.order_by('category__name', 'name')

    return render(request, 'core/warehouse_dashboard.html', {
        'resources': resources,
        'search_query': search_query,
        'sort_by': sort_by
    })

# --- РЕЄСТРАЦІЯ ТА ПРОФІЛЬ ---
def register_user(request):
    if request.user.is_authenticated:
        return redirect_by_role(request.user)

    if request.method == 'POST':
        full_name = request.POST.get('full_name')
        email = request.POST.get('email')
        phone_number = request.POST.get('phone_number')
        password = request.POST.get('password')

        if Users.objects.filter(email=email).exists():
            messages.error(request, 'Користувач з таким Email вже зареєстрований.')
        else:
            user = Users.objects.create_user(
                email=email,
                full_name=full_name,
                password=password,
                phone_number=phone_number,
                role='applicant' 
            )
            messages.success(request, 'Реєстрація успішна! Тепер ви можете увійти.')
            return redirect('login')

    return render(request, 'core/register.html')

@login_required(login_url='login')
def profile_view(request):
    if request.method == 'POST':
        request.user.full_name = request.POST.get('full_name')
        request.user.phone_number = request.POST.get('phone_number')
        request.user.save()
        messages.success(request, 'Ваш профіль успішно оновлено.')
        return redirect('profile')

    return render(request, 'core/profile.html')

# --- АНАЛІТИКА ТА ЗВІТИ ---
@login_required(login_url='login')
def analytics_dashboard(request):
    if request.user.role not in ['admin', 'coordinator']:
        messages.error(request, "У вас немає доступу до розділу аналітики.")
        return redirect('dashboard')

    total_requests = Requests.objects.count()
    completed_requests = Requests.objects.filter(status__in=['dispatched', 'completed']).count()
    total_deliveries = Deliveries.objects.count()

    category_volumes = DeliveryItems.objects.values(
        'resource__category__name', 
        'resource__unit'
    ).annotate(
        total_issued=Sum('quantity_dispatched')
    ).order_by('-total_issued')

    context = {
        'total_requests': total_requests,
        'completed_requests': completed_requests,
        'total_deliveries': total_deliveries,
        'category_volumes': category_volumes,
    }
    return render(request, 'core/analytics.html', context)

@login_required(login_url='login')
def export_analytics_csv(request):
    if request.user.role not in ['admin', 'coordinator']:
        return HttpResponse("Unauthorized", status=401)

    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="humanitarian_analytics.csv"'
    response.write(u'\ufeff'.encode('utf8'))
    writer = csv.writer(response, delimiter=';') 
    writer.writerow(['ID Накладної', 'Дата', 'Категорія', 'Назва товару', 'Видана кількість', 'Одиниці', 'Координатор (Хто видав)'])

    items = DeliveryItems.objects.select_related(
        'delivery', 'resource__category', 'delivery__dispatched_by_user'
    ).order_by('-delivery__created_at')

    for item in items:
        cat_name = item.resource.category.name if item.resource.category else 'Без категорії'
        writer.writerow([
            item.delivery.delivery_id,
            item.delivery.created_at.strftime("%d.%m.%Y %H:%M"),
            cat_name,
            item.resource.name,
            str(item.quantity_dispatched).replace('.', ','),
            item.resource.unit,
            item.delivery.dispatched_by_user.full_name
        ])

    return response