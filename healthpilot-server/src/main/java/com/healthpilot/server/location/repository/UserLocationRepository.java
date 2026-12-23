package com.healthpilot.server.location.repository;

import com.healthpilot.server.location.entity.UserLocationEntity;

import org.springframework.data.jpa.repository.JpaRepository;

public interface UserLocationRepository
        extends JpaRepository<UserLocationEntity, Long> {

}