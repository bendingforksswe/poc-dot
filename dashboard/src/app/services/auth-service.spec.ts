import { TestBed } from '@angular/core/testing';
import { AuthService } from './auth-service';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';

describe('AuthService', () => {
  let service: AuthService;
  let http: HttpTestingController;

  beforeEach(() => {
    sessionStorage.clear();
    TestBed.configureTestingModule({
      providers: [provideHttpClient(), provideHttpClientTesting()]
    });
    service = TestBed.inject(AuthService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    http.verify();
    sessionStorage.clear();
  });

  it('should be created', () => {
    expect(service).toBeTruthy();
  });

  it('should require credentials', () => {
    let error: unknown;
    service.login('', '').subscribe({
      error: value => error = value
    });
    expect(error).toBeTruthy();
  });

  it('authenticates against the application server and stores the returned session', () => {
    const user = {
      subject: 'user-id',
      name: 'Test User',
      email: 'test@example.com',
      preferredUsername: 'test@example.com'
    };

    service.login('test@example.com', 'Password1!').subscribe();

    const request = http.expectOne('/api/auth/login');
    expect(request.request.method).toBe('POST');
    expect(request.request.body).toEqual({
      email: 'test@example.com',
      password: 'Password1!'
    });
    request.flush({ sessionId: 'session-id', sessionToken: 'session-token', user });

    expect(service.isAuthenticated()).toBe(true);
    expect(service.getAccessToken()).toBe('session-token');
    expect(service.getUser()).toEqual(user);
    expect(sessionStorage.getItem('zitadel_session_id')).toBe('session-id');
  });
});
