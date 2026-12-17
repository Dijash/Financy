import json

from django.contrib import messages
from django.contrib.auth import login
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST
from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from .decorators import admin_only
from .models import PasskeyCredential


def _get_rp_id_and_origin(request):
    host = request.get_host().split(':')[0]
    origin = f'{request.scheme}://{request.get_host()}'
    return host, origin


@admin_only
@require_POST
def passkey_register_options(request):
    """Return WebAuthn registration options for the logged-in admin."""
    rp_id, _ = _get_rp_id_and_origin(request)
    existing = [
        PublicKeyCredentialDescriptor(id=bytes(pk.credential_id))
        for pk in request.user.passkeys.all()
    ]
    options = generate_registration_options(
        rp_id=rp_id,
        rp_name='Financy',
        user_id=str(request.user.pk).encode('utf-8'),
        user_name=request.user.username,
        user_display_name=request.user.get_full_name() or request.user.username,
        exclude_credentials=existing,
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
    )
    request.session['webauthn_reg_challenge'] = bytes_to_base64url(options.challenge)
    return JsonResponse(json.loads(options_to_json(options)))


@admin_only
@require_POST
def passkey_register_verify(request):
    """Verify and store a new Face/Biometric PasskeyCredential for the admin."""
    rp_id, origin = _get_rp_id_and_origin(request)
    challenge = request.session.pop('webauthn_reg_challenge', None)
    if not challenge:
        return JsonResponse({'error': 'Registration session expired. Try again.'}, status=400)

    try:
        payload = json.loads(request.body.decode('utf-8'))
        credential = payload.get('credential')
        device_name = (payload.get('name') or 'My Device').strip()[:100] or 'My Device'
        verification = verify_registration_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(challenge),
            expected_rp_id=rp_id,
            expected_origin=origin,
            require_user_verification=True,
        )
    except Exception as exc:
        return JsonResponse({'error': f'Face/Biometric registration failed: {exc}'}, status=400)

    PasskeyCredential.objects.create(
        user=request.user,
        name=device_name,
        credential_id=verification.credential_id,
        public_key=verification.credential_public_key,
        sign_count=verification.sign_count,
    )
    return JsonResponse({'ok': True, 'name': device_name})


@admin_only
@require_POST
def passkey_delete_view(request, pk):
    """Delete a registered Face/Biometric passkey."""
    passkey = get_object_or_404(PasskeyCredential, pk=pk, user=request.user)
    passkey.delete()
    messages.success(request, f'Removed biometric passkey "{passkey.name}".')
    return redirect('/')


@require_POST
def passkey_login_options(request):
    """Return WebAuthn authentication options for registered admin passkeys."""
    rp_id, _ = _get_rp_id_and_origin(request)
    creds = PasskeyCredential.objects.filter(
        user__is_active=True,
        user__is_superuser=True,
    )
    if not creds.exists():
        return JsonResponse(
            {'error': 'No Face/Biometric passkey registered yet. Log in once with password and register your device.'},
            status=400,
        )

    allow_credentials = [
        PublicKeyCredentialDescriptor(id=bytes(pk.credential_id))
        for pk in creds
    ]
    options = generate_authentication_options(
        rp_id=rp_id,
        allow_credentials=allow_credentials,
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    request.session['webauthn_auth_challenge'] = bytes_to_base64url(options.challenge)
    return JsonResponse(json.loads(options_to_json(options)))


@require_POST
def passkey_login_verify(request):
    """Verify WebAuthn Face/Biometric assertion and log in the admin superuser."""
    rp_id, origin = _get_rp_id_and_origin(request)
    challenge = request.session.pop('webauthn_auth_challenge', None)
    if not challenge:
        return JsonResponse({'error': 'Authentication session expired. Try again.'}, status=400)

    try:
        payload = json.loads(request.body.decode('utf-8'))
        credential = payload.get('credential') or {}
        raw_id = base64url_to_bytes(credential.get('rawId') or credential.get('id') or '')
        passkey = PasskeyCredential.objects.select_related('user').get(credential_id=raw_id)
    except PasskeyCredential.DoesNotExist:
        return JsonResponse({'error': 'Unrecognized biometric passkey.'}, status=403)
    except Exception as exc:
        return JsonResponse({'error': f'Invalid biometric payload: {exc}'}, status=400)

    if not (passkey.user.is_active and passkey.user.is_superuser):
        return JsonResponse({'error': 'Access Denied: Admin credentials required.'}, status=403)

    try:
        verification = verify_authentication_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(challenge),
            expected_rp_id=rp_id,
            expected_origin=origin,
            credential_public_key=bytes(passkey.public_key),
            credential_current_sign_count=passkey.sign_count,
            require_user_verification=True,
        )
    except Exception as exc:
        return JsonResponse({'error': f'Biometric verification failed: {exc}'}, status=403)

    passkey.sign_count = verification.new_sign_count
    passkey.save(update_fields=['sign_count'])
    login(request, passkey.user)
    return JsonResponse({'ok': True, 'redirect': '/'})
