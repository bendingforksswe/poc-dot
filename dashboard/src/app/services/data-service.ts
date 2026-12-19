import { inject, Service } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { Device } from '../model/device';
import { Home } from '../model/home';
import { Room } from '../model/room';
import { User } from '../model/user';

@Service()
export class DataService {

    private readonly endpoint: string = "http://localhost:8081/api";

    private readonly http: HttpClient = inject(HttpClient);

    constructor() {}

    public getDevices(): Observable<Device[]> {
        return this.http.get<Device[]>(this.endpoint + "/devices");
    }

    public getDevice(id: string): Observable<Device> {
        return this.http.get<Device>(this.endpoint + "/devices/device/" + id);
    }

    public getHomes(): Observable<Home[]> {
        return this.http.get<Home[]>(this.endpoint + "/homes");
    }

    public getHome(id: string): Observable<Home> {
        return this.http.get<Home>(this.endpoint + "/homes/home/" + id);
    }

    public addHome(home: Partial<Home> & { owner_id: string; name: string }): Observable<Home> {
        return this.http.post<Home>(this.endpoint + "/homes/home", home);
    }

    public updateHome(id: string, home: Partial<Omit<Home, "id">>): Observable<Home> {
        return this.http.put<Home>(this.endpoint + "/homes/home/" + id, home);
    }

    public deleteHome(id: string): Observable<void> {
        return this.http.delete<void>(this.endpoint + "/homes/home/" + id);
    }

    public getRooms(): Observable<Room[]> {
        return this.http.get<Room[]>(this.endpoint + "/rooms");
    }

    public getRoomsInHome(homeId: string): Observable<Room[]> {
        return this.http.get<Room[]>(this.endpoint + "/rooms/in-home/" + homeId);
    }

    public getRoom(id: string): Observable<Room> {
        return this.http.get<Room>(this.endpoint + "/rooms/room/" + id);
    }

    public addRoom(room: Partial<Room> & { home_id: string; name: string }): Observable<Room> {
        return this.http.post<Room>(this.endpoint + "/rooms/room", room);
    }

    public updateRoom(id: string, room: Partial<Omit<Room, "id">>): Observable<Room> {
        return this.http.put<Room>(this.endpoint + "/rooms/room/" + id, room);
    }

    public deleteRoom(id: string): Observable<void> {
        return this.http.delete<void>(this.endpoint + "/rooms/room/" + id);
    }

    public getMessages() {
        return this.http.get(this.endpoint + "/messages");
    }

    public getUsers(): Observable<User[]> {
        return this.http.get<User[]>(this.endpoint + "/users");
    }

    public getUser(id: string) {
        return this.http.get(this.endpoint + "/users/user/" + id);
    }

}
