import { inject, Service } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { BehaviorSubject, Observable, from, map, of, switchMap, tap, throwError } from 'rxjs';

interface AuthConfig {
    issuer: string;
    clientId: string;
    redirectUri?: string;
    postLogoutRedirectUri?: string;
}

interface DiscoveryDocument {
    authorization_endpoint: string;
    token_endpoint: string;
    userinfo_endpoint: string;
    end_session_endpoint?: string;
}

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

@Service()
export class AuthService {
    private readonly http = inject(HttpClient);
    private discovery?: DiscoveryDocument;
    private config?: AuthConfig;
    private readonly userSubject = new BehaviorSubject<AuthenticatedUser | null>(null);
    readonly user$ = this.userSubject.asObservable();

    login(username: string, password: string): Observable<void> {
        if (!username || !password) {
            return throwError(() => new Error('Username and password are required'));
        }

        const verifier = this.createRandomString(64);
        const state = this.createRandomString(32);

        return this.loadDiscovery().pipe(
            switchMap(discovery =>
                this.sha256(verifier).pipe(map(challenge => ({ discovery, challenge })))
            ),
            tap(({ discovery, challenge }) => {
                const redirectUri = this.config!.redirectUri ?? `${window.location.origin}/`;
                sessionStorage.setItem('zitadel_code_verifier', verifier);
                sessionStorage.setItem('zitadel_state', state);

                let parameters = new HttpParams()
                    .set('client_id', this.config!.clientId)
                    .set('response_type', 'code')
                    .set('redirect_uri', redirectUri)
                    .set('scope', 'openid profile email')
                    .set('code_challenge', challenge)
                    .set('code_challenge_method', 'S256')
                    .set('state', state);
                if (username) {
                    parameters = parameters.set('login_hint', username);
                }

                window.location.assign(`${discovery.authorization_endpoint}?${parameters.toString()}`);
            }),
            map(() => undefined)
        );
    }

    register(input: RegistrationInput): Observable<RegistrationResult> {
        return this.http.post<RegistrationResult>('/api/auth/register', input);
    }

    handleCallback(): Observable<boolean> {
        const url = new URL(window.location.href);
        const code = url.searchParams.get('code');
        if (!code) {
            return from([this.isAuthenticated()]);
        }

        const state = url.searchParams.get('state');
        if (state !== sessionStorage.getItem('zitadel_state')) {
            return throwError(() => new Error('Invalid OIDC state'));
        }

        return this.loadDiscovery().pipe(
            switchMap(discovery => {
                const body = new HttpParams()
                    .set('grant_type', 'authorization_code')
                    .set('code', code)
                    .set('redirect_uri', this.config!.redirectUri ?? `${window.location.origin}/`)
                    .set('client_id', this.config!.clientId)
                    .set('code_verifier', sessionStorage.getItem('zitadel_code_verifier') ?? '');

                return this.http.post<{ access_token: string; id_token?: string; refresh_token?: string }>(
                    discovery.token_endpoint,
                    body.toString(),
                    { headers: { 'Content-Type': 'application/x-www-form-urlencoded' } }
                );
            }),
            tap(token => {
                sessionStorage.setItem('zitadel_access_token', token.access_token);
                if (token.id_token) {
                    sessionStorage.setItem('zitadel_id_token', token.id_token);
                }
                if (token.refresh_token) {
                    sessionStorage.setItem('zitadel_refresh_token', token.refresh_token);
                }
                sessionStorage.removeItem('zitadel_code_verifier');
                sessionStorage.removeItem('zitadel_state');
                window.history.replaceState({}, document.title, '/');
            }),
            switchMap(() => this.loadUser()),
            map(user => user !== null)
        );
    }

    logout(): void {
        const idToken = sessionStorage.getItem('zitadel_id_token');
        sessionStorage.removeItem('zitadel_access_token');
        sessionStorage.removeItem('zitadel_id_token');
        sessionStorage.removeItem('zitadel_refresh_token');
        this.userSubject.next(null);

        if (!this.config) {
            window.location.assign('/');
            return;
        }
        if (this.discovery?.end_session_endpoint) {
            const returnUri = this.config.postLogoutRedirectUri ?? `${window.location.origin}/`;
            let parameters = new HttpParams()
                .set('post_logout_redirect_uri', returnUri)
                .set('client_id', this.config.clientId);
            if (idToken) {
                parameters = parameters.set('id_token_hint', idToken);
            }
            window.location.assign(`${this.discovery.end_session_endpoint}?${parameters.toString()}`);
            return;
        }
        window.location.assign('/');
    }

    isAuthenticated(): boolean {
        return !!sessionStorage.getItem('zitadel_access_token');
    }

    getAccessToken(): string | null {
        return sessionStorage.getItem('zitadel_access_token');
    }

    getUser(): AuthenticatedUser | null {
        return this.userSubject.value;
    }

    loadUser(): Observable<AuthenticatedUser | null> {
        const accessToken = this.getAccessToken();
        if (!accessToken) {
            this.userSubject.next(null);
            return of(null);
        }

        return this.loadDiscovery().pipe(
            switchMap(discovery =>
                this.http.get<{
                    sub: string;
                    name?: string;
                    email?: string;
                    preferred_username?: string;
                }>(discovery.userinfo_endpoint, {
                    headers: { Authorization: `Bearer ${accessToken}` }
                })
            ),
            map(claims => ({
                subject: claims.sub,
                name: claims.name,
                email: claims.email,
                preferredUsername: claims.preferred_username
            })),
            tap(user => this.userSubject.next(user))
        );
    }

    private loadConfig(): Observable<AuthConfig> {
        if (this.config) {
            return from([this.config]);
        }
        return this.http.get<AuthConfig>('/assets/auth-config.json').pipe(
            tap(config => {
                config.redirectUri ??= `${window.location.origin}/`;
                config.postLogoutRedirectUri ??= `${window.location.origin}/`;
                this.config = config;
            })
        );
    }

    private loadDiscovery(): Observable<DiscoveryDocument> {
        if (this.discovery) {
            return from([this.discovery]);
        }
        return this.loadConfig().pipe(
            switchMap(config =>
                this.http.get<DiscoveryDocument>(`${config.issuer}/.well-known/openid-configuration`)
            ),
            tap(discovery => {
                this.discovery = discovery;
            })
        );
    }

    private createRandomString(length: number): string {
        const values = new Uint8Array(length);
        crypto.getRandomValues(values);
        return btoa(String.fromCharCode(...values))
            .replace(/\+/g, '-')
            .replace(/\//g, '_')
            .replace(/=+$/, '')
            .slice(0, length);
    }

    private sha256(value: string): Observable<string> {
        return from(crypto.subtle.digest('SHA-256', new TextEncoder().encode(value))).pipe(
            map(digest => btoa(String.fromCharCode(...new Uint8Array(digest)))
                .replace(/\+/g, '-')
                .replace(/\//g, '_')
                .replace(/=+$/, '')
            )
        );
    }
}
