import { inject, Service } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { Device } from '../model/device';
import { Home } from '../model/home';

@Service()
export class DataService {

    private readonly endpoint: string = "";

    private readonly http: HttpClient = inject(HttpClient);

    constructor() {}

    public getDevices(): Observable<Device[]> {
        return this.http.get<Device[]>(this.endpoint + "/db/devices");
    }

    public getDevice(id: string): Observable<Device> {
        return this.http.get<Device>(this.endpoint + "/db/devices/device/" + id);
    }

    public getHomes(): Observable<Home[]> {
        return this.http.get<Home[]>(this.endpoint + "/db/homes");
    }

    public getHome(id: string): Observable<Home> {
        return this.http.get<Home>(this.endpoint + "/db/homes/home/" + id);
    }

    public getMessages() {
        return this.http.get(this.endpoint + "/db/messages");
    }

    public getUsers() {
        return this.http.get(this.endpoint + "/db/users");
    }

    public getUser(id: string) {
        return this.http.get(this.endpoint + "/db/users/user/" + id);
    }

}
