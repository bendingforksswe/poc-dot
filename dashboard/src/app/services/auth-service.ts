import { inject, Service } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { BehaviorSubject, Observable, map, of, throwError } from 'rxjs';

export interface AuthenticatedUser {
    subject: string;
    name?: string;
    email?: string;
    preferredUsername?: string;
}

export interface RegistrationInput {
    firstName: string;
    lastName: string;
    email: string;
    password: string;
}

export interface RegistrationResult {
    userId: string;
}

interface LoginResult {
    sessionId: string;
    sessionToken: string;
    user: AuthenticatedUser;
}

const SESSION_ID_KEY = 'zitadel_session_id';
const SESSION_TOKEN_KEY = 'zitadel_session_token';
const USER_KEY = 'zitadel_user';

@Service()
export class AuthService {
    private readonly http = inject(HttpClient);
    private readonly userSubject = new BehaviorSubject<AuthenticatedUser | null>(this.readStoredUser());
    readonly user$ = this.userSubject.asObservable();

    login(email: string, password: string): Observable<void> {
        if (!email || !password) {
            return throwError(() => new Error('Email and password are required'));
        }

        return this.http.post<LoginResult>('/api/auth/login', { email, password }).pipe(
            map(result => {
                sessionStorage.setItem(SESSION_ID_KEY, result.sessionId);
                sessionStorage.setItem(SESSION_TOKEN_KEY, result.sessionToken);
                sessionStorage.setItem(USER_KEY, JSON.stringify(result.user));
                this.userSubject.next(result.user);
            })
        );
    }

    register(input: RegistrationInput): Observable<RegistrationResult> {
        return this.http.post<RegistrationResult>('/api/auth/register', input);
    }

    logout(): void {
        const sessionId = sessionStorage.getItem(SESSION_ID_KEY);
        const sessionToken = sessionStorage.getItem(SESSION_TOKEN_KEY);
        this.clearSession();

        if (!sessionId || !sessionToken) {
            window.location.assign('/login');
            return;
        }

        this.http.post<void>('/api/auth/logout', { sessionId, sessionToken }).subscribe({
            next: () => window.location.assign('/login'),
            error: error => {
                console.error('Unable to terminate the Zitadel session', error);
                window.location.assign('/login');
            }
        });
    }

    isAuthenticated(): boolean {
        return !!sessionStorage.getItem(SESSION_ID_KEY) &&
            !!sessionStorage.getItem(SESSION_TOKEN_KEY);
    }

    getAccessToken(): string | null {
        return sessionStorage.getItem(SESSION_TOKEN_KEY);
    }

    getUser(): AuthenticatedUser | null {
        return this.userSubject.value;
    }

    loadUser(): Observable<AuthenticatedUser | null> {
        return of(this.userSubject.value);
    }

    private readStoredUser(): AuthenticatedUser | null {
        const storedUser = sessionStorage.getItem(USER_KEY);
        if (!storedUser) {
            return null;
        }

        try {
            const user: unknown = JSON.parse(storedUser);
            if (typeof user === 'object' && user !== null && 'subject' in user) {
                if (typeof user.subject !== 'string') {
                    throw new Error('Stored user has no subject');
                }
                return {
                    subject: user.subject,
                    name: 'name' in user && typeof user.name === 'string' ? user.name : undefined,
                    email: 'email' in user && typeof user.email === 'string' ? user.email : undefined,
                    preferredUsername: 'preferredUsername' in user &&
                        typeof user.preferredUsername === 'string'
                        ? user.preferredUsername
                        : undefined
                };
            }
            throw new Error('Stored user has an invalid shape');
        } catch (error) {
            console.error('Unable to read the stored authenticated user', error);
        }
        sessionStorage.removeItem(USER_KEY);
        return null;
    }

    private clearSession(): void {
        sessionStorage.removeItem(SESSION_ID_KEY);
        sessionStorage.removeItem(SESSION_TOKEN_KEY);
        sessionStorage.removeItem(USER_KEY);
        this.userSubject.next(null);
    }
}
